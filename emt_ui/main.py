# ui/main.py - Main tracker UI

import tkinter as tk
from PIL import Image, ImageTk
from emt_models.power import pledgedPower
from emt_models.system import systems
import os
from config import config
from emt_core.logging import logger
from emt_core.config import configPlugin
from emt_ui.details import show_power_info
from emt_ui.palette import get_theme_colors, luminance, theme_ready
from emt_core.state import state


# ms between looks for EDMC's theme while the panel waits for it
THEME_RETRY_MS = 100
# Labels that hide_stats takes off the panel
_STAT_WIDGETS = ('pledgedLabel', 'powerValue', 'rankLabel', 'rankValue', 'totalLabel',
                 'totalValue', 'economySecurityLabel', 'allegianceGovPopLabel')


def _population_text(population):
    """Population as 'Pop: 4.1M': B, M and K from 100K, the complete number below."""
    if population >= 1_000_000_000:  # Billions
        return f"Pop: {population / 1_000_000_000:.1f}B"

    if population >= 1_000_000:  # Millions
        return f"Pop: {population / 1_000_000:.1f}M"

    if population >= 100_000:  # 100K+
        return f"Pop: {population / 1_000:.1f}K"

    # < 100K: show complete number
    return f"Pop: {population:,}"


class TrackerFrame:
    def __init__(self, parent=None, newest=False):
        self.parent = parent
        self.newest = newest
        self.icondelete = None
        self.plugin_dir = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
        self.assetspath = os.path.join(self.plugin_dir, "assets")

        # Initialize all frame and widget references
        self.frame = None
        self.frames = {}  # Store all row frames
        self.widgets = {}  # Store all widgets

    def get_scale_factor(self, current_width: int, current_height: int,
                         base_width: int = 2560, base_height: int = 1440) -> float:
        scale_x = current_width / base_width
        scale_y = current_height / base_height

        return min(scale_x, scale_y)

    def _get_dim_color(self, hex_color):
        """Get a dimmer version of the color (50% towards background, 40% on a light theme)"""
        try:
            colors = get_theme_colors()
            bg = colors['bg'].lstrip('#')
            fg = hex_color.lstrip('#')

            # Parse colors
            bg_r, bg_g, bg_b = int(bg[0:2], 16), int(bg[2:4], 16), int(bg[4:6], 16)
            fg_r, fg_g, fg_b = int(fg[0:2], 16), int(fg[2:4], 16), int(fg[4:6], 16)

            # 50 % keeps the dark-theme look; on EDMC's light default it is 3.87:1, 40 % is 5.5:1.
            weight = 0.5 if luminance(colors['bg']) < 0.5 else 0.4
            r = int(fg_r * (1 - weight) + bg_r * weight)
            g = int(fg_g * (1 - weight) + bg_g * weight)
            b = int(fg_b * (1 - weight) + bg_b * weight)

            return f'#{r:02x}{g:02x}{b:02x}'
        except Exception:
            return '#888888'

    def load_and_scale_image(self, path: str, scale: float) -> Image:
        image = Image.open(path)
        new_size = (int(image.width * scale), int(image.height * scale))
        try:
            resample_filter = Image.Resampling.LANCZOS
        except AttributeError:
            resample_filter = Image.LANCZOS

        return image.resize(new_size, resample_filter)

    def update_display(self, currentSystemFlying):
        if not currentSystemFlying:
            return

        colors = get_theme_colors()

        # Update power information with split labels
        self.widgets['powerValue']['text'] = f"{pledgedPower.Power}"
        self.widgets['rankValue']['text'] = f"{pledgedPower.Rank}"
        self.widgets['sessionValue']['text'] = f"{pledgedPower.MeritsSession:,}"
        self.widgets['totalValue']['text'] = f"{pledgedPower.Merits:,}"

        # Update visibility based on hide_stats config
        self._show_stats(not configPlugin.hide_stats.get())

        # Enable buttons if system is available
        if not currentSystemFlying.StarSystem:
            logger.info("No Current System")
            return

        self.widgets['showButton'].config(state=tk.NORMAL)
        self.widgets['resetButton'].config(state=tk.NORMAL)

        try:
            self._show_system(currentSystemFlying, colors)
        except KeyError as e:
            logger.debug(f"KeyError for current system '{currentSystemFlying}': {e}")

        self.widgets['currentSystemLabel'].grid()

    def _show_stats(self, visible):
        """Show or hide the PowerPlay stats labels."""
        for key in _STAT_WIDGETS:
            if visible:
                self.widgets[key].grid()
            else:
                self.widgets[key].grid_remove()

    def _show_system(self, system, colors):
        """Fill rows 3-7 from the system being flown. Raises KeyError for a missing widget."""
        power = system.getSystemStatePowerPlay(pledged=pledgedPower.Power)[0]
        powerprogress = system.getSystemProgressNumber()
        powerprogress_percent = f"{powerprogress:.2f}%" if powerprogress is not None else "--%"

        self._show_merits(system, colors)

        # System state with progress - colored state word
        state_text = system.getSystemStateText()

        # State text - use theme color for all states
        self.widgets['stateWord']['text'] = f"{state_text}"
        self.widgets['stateDetails']['text'] = f"({powerprogress_percent}) {power}"

        self._show_net(system, colors)
        self._show_economy(system, colors)
        self._show_allegiance(system, colors)

    def _show_merits(self, system, colors):
        """System name with merits - highlight merits if > 0."""
        merits = system.Merits
        has_merits = merits > 0
        self.widgets['currentSystemLabel']['text'] = f"'{system.StarSystem}'"
        if has_merits:
            self.widgets['meritsGainedLabel']['text'] = f"+{merits:,} merits"
            self.widgets['meritsGainedLabel']['fg'] = colors['positive']
            return

        self.widgets['meritsGainedLabel']['text'] = "0 merits"
        self.widgets['meritsGainedLabel']['fg'] = colors['fg']

    def _show_net(self, system, colors):
        """Handle power cycle information with color coding."""
        if system.PowerplayConflictProgress:
            self.widgets['netLabel']['text'] = "Conflict in progress"
            self.widgets['netLabel']['fg'] = colors['conflict']
            return

        reinf = system.PowerplayStateReinforcement
        real_um = getattr(system, 'RealUndermining', system.PowerplayStateUndermining)
        decay = system.PowerplayStateUndermining - real_um
        if reinf == 0 and real_um == 0:
            self.widgets['netLabel']['text'] = ""
            return

        decay_str = f" ({decay:,} decay)" if decay > 0 else ""
        if real_um > reinf:
            net_color = colors['negative']
            arrow = chr(0x25BC)
        elif reinf > real_um:
            net_color = colors['positive']
            arrow = chr(0x25B2)
        else:
            net_color = colors['fg']
            arrow = ""

        self.widgets['netLabel']['text'] = f"UM: {real_um:,}{decay_str} | Reinf: {reinf:,} {arrow}"
        self.widgets['netLabel']['fg'] = net_color

    def _show_economy(self, system, colors):
        """Show economy and security if available."""
        primary = getattr(system, 'PrimaryEconomy', None)
        secondary = getattr(system, 'SecondaryEconomy', None)
        security = getattr(system, 'SystemSecurity', None)
        if 'economySecurityLabel' not in self.widgets:
            return

        parts = []

        # Build economy part
        if primary:
            if secondary and secondary != "None":
                parts.append(f"{primary} / {secondary}")
            else:
                parts.append(f"{primary}")

        # Add security part
        if security:
            parts.append(f"Security: {security}")

        # Combine parts with " - " separator
        if not parts:
            self.widgets['economySecurityLabel']['text'] = ""
            return

        self.widgets['economySecurityLabel']['text'] = " - ".join(parts)
        self.widgets['economySecurityLabel']['fg'] = colors['fg']

    def _show_allegiance(self, system, colors):
        """Show allegiance, government, and population if available."""
        allegiance = getattr(system, 'SystemAllegiance', None)
        government = getattr(system, 'SystemGovernment', None)
        population = getattr(system, 'Population', None)
        if 'allegianceGovPopLabel' not in self.widgets:
            return

        parts = []

        # Format: Federation (Democracy) - Pop: 4.1M
        if allegiance:
            if government:
                parts.append(f"{allegiance} ({government})")
            else:
                parts.append(f"{allegiance}")

        if population and population > 0:
            parts.append(_population_text(population))

        if not parts:
            self.widgets['allegianceGovPopLabel']['text'] = ""
            return

        self.widgets['allegianceGovPopLabel']['text'] = " - ".join(parts)
        self.widgets['allegianceGovPopLabel']['fg'] = colors['fg']

    def create_tracker_frame(self, reset, auto_update):
        stateButton = tk.NORMAL if len(systems) > 0 else tk.DISABLED
        colors = get_theme_colors()

        # Dim color for labels
        dim_color = self._get_dim_color(colors['fg'])

        # Create main frame
        self.frame = tk.Frame(self.parent, name="eliteMeritTrackerComponentframe")
        self._create_row_frames()
        self._create_power_labels(colors, dim_color)
        self._create_system_labels(colors, dim_color)
        self._load_icon()

        show_stats = not configPlugin.hide_stats.get()
        self._grid_power_rows(show_stats)
        self._grid_system_rows(show_stats)

        self._create_buttons(reset, auto_update, colors, stateButton)
        self.frame.after(THEME_RETRY_MS, self.apply_theme)

    def _create_row_frames(self):
        """Create row frames (now with 2 extra rows for economy and reserve level)."""
        for i in range(1, 10):
            frame_name = f"frame_row{i}"
            self.frames[frame_name] = tk.Frame(
                self.frame, name=f"eliteMeritTrackerComponentframe_row{i}")
            sticky = "we" if i == 6 else "w"
            pady = 2 if i == 6 else 0
            self.frames[frame_name].grid(row=i-1, column=0, columnspan=3, sticky=sticky,
                                         padx=0, pady=pady)

    def _add_label(self, key, row, text, **options):
        """Create the left-aligned label `key` in row frame `row`, named after the key."""
        self.widgets[key] = tk.Label(
            self.frames[f'frame_row{row}'], text=text, anchor="w", justify="left",
            name=f"eliteMeritTrackerComponent{key}", **options
        )

    def _create_power_labels(self, colors, dim_color):
        """Rows 1-2: pledged power and rank, session and total merits."""
        # Row 1: "Pledged:" (dim) + Power name (bright) + "Rank:" (dim) + rank value (bright)
        self._add_label('pledgedLabel', 1, "Pledged:", fg=dim_color)
        self._add_label('powerValue', 1, f"{pledgedPower.Power}", fg=colors['fg'])
        self._add_label('rankLabel', 1, "Rank:", fg=dim_color)
        self._add_label('rankValue', 1, f"{pledgedPower.Rank}", fg=colors['fg'])
        # Keep original for compatibility
        self._add_label('power', 1, "")

        # Row 2: "Session:" (dim) + value (bright) + "Total:" (dim) + value (highlight)
        self._add_label('sessionLabel', 2, "Session:", fg=dim_color)
        self._add_label('sessionValue', 2, f"{pledgedPower.MeritsSession:,}", fg=colors['fg'])
        self._add_label('totalLabel', 2, "Total:", fg=dim_color)
        self._add_label('totalValue', 2, f"{pledgedPower.Merits:,}", fg=colors['fg'])
        # Keep original for compatibility
        self._add_label('powerMerits', 2, "")

    def _create_system_labels(self, colors, dim_color):
        """Rows 3-7: system, state, net progress, economy, allegiance."""
        # Row 3: System name + merits gained (side by side)
        self._add_label('currentSystemLabel', 3, "Waiting for Events")
        self._add_label('meritsGainedLabel', 3, "")

        # Row 4: System state (Stronghold, etc.) - split for colored state word
        self._add_label('stateWord', 4, "Powerplay")
        self._add_label('stateDetails', 4, "Status")
        # Keep original for compatibility
        self._add_label('systemPowerLabel', 4, "")

        # Row 5: NET progress with color coding
        self._add_label('netLabel', 5, "")

        # Keep old label for compatibility but hide it
        self._add_label('systemPowerStatusLabel', 5, "")

        # Row 6: Economy types and Security (Primary / Secondary - Security: Level)
        self._add_label('economySecurityLabel', 6, "", fg=colors['fg'])

        # Row 7: Allegiance, Government, and Population
        self._add_label('allegianceGovPopLabel', 7, "", fg=dim_color)

    def _load_icon(self):
        """Load and scale the delete icon to the screen."""
        scale = self.get_scale_factor(self.parent.winfo_toplevel().winfo_screenwidth(),
                                      self.parent.winfo_toplevel().winfo_screenheight())
        imagedelete = self.load_and_scale_image(f"{self.assetspath}/delete.png", scale)
        self.icondelete = ImageTk.PhotoImage(imagedelete)

    def _grid_power_rows(self, show_stats):
        """Grid rows 1-2; Pledged, Power, Rank and Total hide with the stats."""
        # Grid Row 1: Pledged + Power + Rank (conditionally hide based on config)
        if show_stats:
            self.widgets['pledgedLabel'].grid(row=0, column=0, sticky='w', padx=0, pady=0)
            self.widgets['powerValue'].grid(row=0, column=1, sticky='w', padx=(2, 8), pady=0)
            self.widgets['rankLabel'].grid(row=0, column=2, sticky='w', padx=0, pady=0)
            self.widgets['rankValue'].grid(row=0, column=3, sticky='w', padx=(2, 0), pady=0)
        else:
            self.widgets['pledgedLabel'].grid_remove()
            self.widgets['powerValue'].grid_remove()
            self.widgets['rankLabel'].grid_remove()
            self.widgets['rankValue'].grid_remove()

        # Grid Row 2: Session + Total (conditionally hide Total based on config)
        self.widgets['sessionLabel'].grid(row=0, column=0, sticky='w', padx=0, pady=0)
        self.widgets['sessionValue'].grid(row=0, column=1, sticky='w', padx=(2, 8), pady=0)
        if show_stats:
            self.widgets['totalLabel'].grid(row=0, column=2, sticky='w', padx=0, pady=0)
            self.widgets['totalValue'].grid(row=0, column=3, sticky='w', padx=(2, 0), pady=0)
        else:
            self.widgets['totalLabel'].grid_remove()
            self.widgets['totalValue'].grid_remove()

    def _grid_system_rows(self, show_stats):
        """Grid rows 3-7; economy and allegiance hide with the stats."""
        # Grid Row 3-7
        self.widgets['currentSystemLabel'].grid(row=0, column=0, sticky='w', padx=0, pady=0)
        self.widgets['meritsGainedLabel'].grid(row=0, column=1, sticky='w', padx=(5, 0), pady=0)
        self.widgets['stateWord'].grid(row=0, column=0, sticky='w', padx=0, pady=0)
        self.widgets['stateDetails'].grid(row=0, column=1, sticky='w', padx=0, pady=0)

        # Grid netLabel always visible
        self.widgets['netLabel'].grid(row=0, column=0, sticky='w', padx=0, pady=0)

        # Grid economySecurityLabel conditionally based on hide_stats
        if show_stats:
            self.widgets['economySecurityLabel'].grid(row=0, column=0, sticky='w', padx=0, pady=0)
            self.widgets['allegianceGovPopLabel'].grid(row=0, column=0, sticky='w', padx=0, pady=0)
        else:
            self.widgets['economySecurityLabel'].grid_remove()
            self.widgets['allegianceGovPopLabel'].grid_remove()

    def _create_buttons(self, reset, auto_update, colors, stateButton):
        """Row 8: reset, update (when one is out) and Overview buttons."""
        self.widgets['resetButton'] = tk.Button(
            self.frames['frame_row8'], image=self.icondelete, command=reset,
            state=stateButton, name="eliteMeritTrackerComponentresetButton"
        )
        self.widgets['resetButton'].pack(side="right", padx=0, pady=2)

        # Update button (if needed)
        if self.newest == 1:
            self.widgets['updateButton'] = tk.Button(
                self.frames['frame_row8'], text="Update Available", command=auto_update,
                fg=colors['negative'], font=("Arial", 10, "bold"), state=tk.NORMAL,
                compound="right", name="eliteMeritTrackerComponentupdateButton"
            )
            self.widgets['updateButton'].pack(side="left", padx=0, pady=2)

        # Show button
        self.widgets['showButton'] = tk.Button(
            self.frames['frame_row8'], text="Overview",
            command=lambda: show_power_info(self.parent, pledgedPower, systems, self),
            state=stateButton, compound="center", name="eliteMeritTrackerComponentshowButton"
        )
        self.widgets['showButton'].pack(side="left", expand=True, fill="both", padx=0, pady=2)

    def apply_theme(self):
        """Recolour the labels whose fg is set at build time, once EDMC's theme is in.

        EDMC leaves a label alone once it has its own fg, so these keep the
        colours of build time - read before EDMC applied its theme - until this runs.
        Called again from prefs_changed for a theme switch.
        """
        if self.frame is None or not self.frame.winfo_exists():
            return

        if not theme_ready():
            self.frame.after(THEME_RETRY_MS, self.apply_theme)
            return

        colors = get_theme_colors()
        dim_color = self._get_dim_color(colors['fg'])
        for key in ('pledgedLabel', 'rankLabel', 'sessionLabel', 'totalLabel',
                    'allegianceGovPopLabel'):
            self.widgets[key]['fg'] = dim_color
        for key in ('powerValue', 'rankValue', 'sessionValue', 'totalValue',
                    'economySecurityLabel'):
            self.widgets[key]['fg'] = colors['fg']
        if 'updateButton' in self.widgets:
            self.widgets['updateButton']['fg'] = colors['negative']

        if state.current_system:
            self.update_display(state.current_system)

    def updateButtonText(self):
        if 'updateButton' in self.widgets:
            self.widgets['updateButton'].config(text="Please Restart EDMC")
            self.update_display(state.current_system)

    def destroy_tracker_frame(self):
        # Destroy all widgets
        for widget in self.widgets.values():
            if widget is not None:
                if hasattr(widget, 'config'):
                    widget.config(command=None)
                if hasattr(widget, 'pack_forget'):
                    widget.pack_forget()
                widget.destroy()

        self.widgets.clear()

        # Clean up icon
        if self.icondelete is not None:
            del self.icondelete
            self.icondelete = None

        # Destroy frames
        for frame in self.frames.values():
            if frame is not None:
                frame.destroy()

        self.frames.clear()

        # Destroy main frame and parent
        if self.frame is not None:
            self.frame.destroy()
            self.frame = None

        if self.parent is not None:
            self.parent.destroy()
            self.parent = None

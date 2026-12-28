"""The Discord report of a system's merits on an FSD jump.

Not called anywhere since commit b2e36e5 (April 2025) removed its call site,
though the settings still offer the "report on FSD jump" option.
"""
from emt_core.autosave import touch
from emt_core.config import configPlugin
from emt_core.duplicate import merit_ledger
from emt_core.report import report
from emt_models.system import systems


def report_on_FSD(sourceSystem):
    """Report system merits on FSD jump if configured"""
    if not configPlugin.discordHook.get() or not configPlugin.reportOnFSDJump.get():
        return

    dcText = configPlugin.copyText.get().replace('@MeritsValue', str(sourceSystem.Merits))
    if '@SystemStatus' in dcText:
        dcText = dcText.replace('@SystemStatus', sourceSystem.getSystemStatusShort())
    dcText = dcText.replace('@System', sourceSystem.StarSystem)
    if '@CPControlling' in dcText:
        dcText = dcText.replace('@CPControlling', _controlling_text(sourceSystem))
    if '@CPOpposition' in dcText:
        dcText = dcText.replace('@CPOpposition', _opposition_text(sourceSystem))
    if '@CPPledged' in dcText:
        pledged = f"Pledged {sourceSystem.PowerplayStateReinforcement}"
        dcText = dcText.replace('@CPPledged', pledged)

    systems[sourceSystem.StarSystem].Merits = 0
    touch(sourceSystem.StarSystem)
    merit_ledger.forget(sourceSystem.StarSystem)
    report.send_to_discord(dcText)


def _controlling_text(sourceSystem):
    """For acquisition systems, show progress percentage instead of reinforcement."""
    conflict = sourceSystem.PowerplayConflictProgress
    if conflict and len(conflict) > 0:
        progress = sourceSystem.getSystemProgressNumber()
        return f"{sourceSystem.ControllingPower} {progress:.2f}%"

    return f"{sourceSystem.ControllingPower} {sourceSystem.PowerplayStateReinforcement}"


def _opposition_text(sourceSystem):
    """For acquisition systems, show 2nd place power progress percentage."""
    conflict = sourceSystem.PowerplayConflictProgress
    if conflict and len(conflict) > 1:
        second_power = conflict[1]
        progress = second_power.progress * 100
        return f"{second_power.power} {progress:.2f}%"

    return f"Opposition {sourceSystem.PowerplayStateUndermining}"

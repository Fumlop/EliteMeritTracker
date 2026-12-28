"""Files and folders older versions left in the plugin folder, and their removal."""
import os
import shutil

from emt_core.logging import logger

# Legacy files that have been moved to subfolders and should be cleaned up
# JSON files are migrated to data/ by storage.py before this cleanup runs
LEGACY_FILES_TO_REMOVE = [
    "pluginUI.py", "pluginDetailsUI.py", "pluginConfigUI.py",  # moved to ui/
    "system.py", "power.py", "backpack.py", "salvage.py", "ppcargo.py",  # moved to models/
    "umdata.py", "reinfdata.py", "acqdata.py",  # moved to ppdata/
    "pluginConfig.py", "plugin_state.py", "storage.py", "merit_log.py",  # moved to core/
    "duplicate.py", "report.py",  # moved to core/
    "test_backpack.py",  # moved to tests/
    "INSTALLATION_GUIDE.md", "CODE_OF_CONDUCT.md", "SECURITY.md",  # moved to docs/
    "systems.json", "power.json", "backpack.json", "salvage.json",  # migrated to data/
]

# Legacy folders that have been renamed to avoid EDMC plugin loading conflicts
LEGACY_FOLDERS_TO_REMOVE = [
    "ui",      # renamed to emt_ui
    "core",    # renamed to emt_core
    "models",  # renamed to emt_models
    "ppdata",  # renamed to emt_ppdata
]


def cleanup_legacy_files(plugin_dir):
    """Backup and remove legacy files/folders that have been moved or renamed.

    JSON files are already migrated to data/ by storage.py before this runs.
    """
    backup_dir = os.path.join(plugin_dir, "backup_legacy")

    for filename in LEGACY_FILES_TO_REMOVE:
        filepath = os.path.join(plugin_dir, filename)
        if os.path.exists(filepath):
            _back_up_file(filepath, backup_dir, filename)

    # Clean up legacy folders (renamed to avoid EDMC conflicts)
    for foldername in LEGACY_FOLDERS_TO_REMOVE:
        folderpath = os.path.join(plugin_dir, foldername)
        if os.path.isdir(folderpath):
            _back_up_folder(folderpath, backup_dir, foldername)


def _back_up_file(filepath, backup_dir, filename):
    """Move one legacy file into backup_dir instead of deleting it."""
    try:
        os.makedirs(backup_dir, exist_ok=True)
        shutil.move(filepath, os.path.join(backup_dir, filename))
        logger.info(f"Backed up legacy file: {filename}")
    except Exception as err:
        logger.warning(f"legacy_backup_failed name={filename} error={type(err).__name__}")


def _back_up_folder(folderpath, backup_dir, foldername):
    """Move one legacy folder into backup_dir, replacing an older backup of it."""
    try:
        os.makedirs(backup_dir, exist_ok=True)
        backup_path = os.path.join(backup_dir, foldername)
        if os.path.exists(backup_path):
            shutil.rmtree(backup_path)

        shutil.move(folderpath, backup_path)
        logger.info(f"Backed up legacy folder: {foldername}")
    except Exception as err:
        logger.warning(f"legacy_backup_failed name={foldername} error={type(err).__name__}")

"""The GitHub updater: release lookup, download and install, and version tag comparison."""
import io
import os
import re
import shutil
import zipfile

import requests

from emt_core import database
from emt_core.config import configPlugin
from emt_core.legacy import cleanup_legacy_files
from emt_core.logging import logger
from emt_core.storage import get_plugin_dir
from emt_models.backpack import save_backpack
from emt_models.power import pledgedPower
from emt_models.salvage import save_salvage
from emt_models.system import dumpSystems

RELEASES_URL = 'https://api.github.com/repos/Fumlop/EliteMeritTracker/releases'
LATEST_RELEASE_URL = RELEASES_URL + '/latest'

# A tag: an optional v, dotted numbers, then anything else marks a pre-release.
TAG_PATTERN = re.compile(r'v?(\d+(?:\.\d+)*)(.*)')


def _get_github_release_data():
    """Fetch latest GitHub release data"""
    try:
        response = requests.get(LATEST_RELEASE_URL, timeout=10)
        return response.json() if response.status_code == 200 else None
    except Exception:
        logger.exception('Error fetching GitHub release data')
        return None


def _get_github_prerelease_data():
    """Fetch latest GitHub pre-release data"""
    try:
        response = requests.get(RELEASES_URL, timeout=10)
        if response.status_code != 200:
            return None

        releases = response.json()
        # Find the first pre-release
        for release in releases:
            if release.get('prerelease', False):
                return release

        return None
    except Exception:
        logger.exception('Error fetching GitHub pre-release data')
        return None


def _backup_data_files():
    """Create backup of all data files before update"""
    try:
        logger.info("Creating data backups before update...")

        # Everything into the database, then one copy of it. A backup per
        # model would make four copies of the same file.
        pledgedPower.dumpJson()
        dumpSystems()
        save_salvage()
        save_backpack()
        database.backup()

        logger.info("Data backups created successfully")
        return True
    except Exception as err:
        logger.error(f"data_backup_failed error={type(err).__name__}")
        return False


def _download_and_extract_update(zip_url):
    """Download the release zip and copy it over the plugin, keeping data/."""
    try:
        _backup_data_files()

        zip_response = requests.get(zip_url, timeout=30)
        if zip_response.status_code != 200:
            logger.error("Failed to download update ZIP")
            return False

        plugin_dir = get_plugin_dir()
        temp_dir = os.path.join(plugin_dir, "temp_update")
        # Clean up legacy files before extracting new structure
        cleanup_legacy_files(plugin_dir)

        extracted_subdir = _extract_zip(zip_response.content, temp_dir)
        if not extracted_subdir or not os.path.isdir(extracted_subdir):
            logger.error("Extracted directory not found")
            return False

        _copy_release(extracted_subdir, plugin_dir)
        _remove_temp_dir(temp_dir)

        return True
    except Exception:
        logger.exception("Error during update download/extraction")
        return False


def _extract_zip(content, temp_dir):
    """Unpack the zip into a fresh temp_dir; return the release folder in it, or None."""
    if os.path.exists(temp_dir):
        shutil.rmtree(temp_dir)
    os.makedirs(temp_dir, exist_ok=True)

    with zipfile.ZipFile(io.BytesIO(content), 'r') as zip_ref:
        zip_ref.extractall(temp_dir)

    for item in os.listdir(temp_dir):
        if item.startswith("Fumlop-EliteMeritTracker-"):
            return os.path.join(temp_dir, item)

    return None


def _copy_release(extracted_subdir, plugin_dir):
    """Copy the release over the plugin folder, but protect the data/ directory."""
    for item in os.listdir(extracted_subdir):
        # Skip data/ directory to preserve user data
        if item == "data":
            logger.info("Skipping data/ directory during update to preserve user data")
            continue

        src_path = os.path.join(extracted_subdir, item)
        dest_path = os.path.join(plugin_dir, item)
        _copy_item(src_path, dest_path)


def _copy_item(src_path, dest_path):
    """Copy one file, or one folder replacing what is there."""
    if not os.path.isdir(src_path):
        shutil.copy2(src_path, dest_path)
        return

    if os.path.exists(dest_path):
        shutil.rmtree(dest_path)
    shutil.copytree(src_path, dest_path)


def _remove_temp_dir(temp_dir):
    """Delete the temp_update folder; a failure is only logged."""
    try:
        shutil.rmtree(temp_dir)
    except Exception as err:
        logger.warning(f"temp_update_cleanup_failed error={type(err).__name__}")


def auto_update(frame):
    """Download and install plugin update; `frame` is the panel whose button then changes."""
    data = _get_github_release_data()
    if not data:
        logger.error("Failed to fetch latest release information")
        return

    zip_url = data.get("zipball_url")
    if not zip_url:
        logger.error("No ZIP file found in latest release")
        return

    logger.info(f"Downloading update from {zip_url}")
    if not _download_and_extract_update(zip_url):
        logger.error("Update installation failed")
        return

    logger.info("Update successfully installed. Restart required.")
    frame.updateButtonText()


def update_to_prerelease():
    """Download and install pre-release version"""
    data = _get_github_prerelease_data()
    if not data:
        logger.error("No pre-release version found")
        return False

    zip_url = data.get("zipball_url")
    if not zip_url:
        logger.error("No ZIP file found in pre-release")
        return False

    version = data.get('tag_name', 'unknown')
    logger.info(f"Downloading pre-release {version} from {zip_url}")
    if not _download_and_extract_update(zip_url):
        logger.error("Pre-release installation failed")
        return False

    configPlugin.beta = True
    configPlugin.dumpConfig()
    logger.info(f"Pre-release {version} installed. Restart required.")

    return True


def revert_to_release():
    """Revert from beta to latest stable release"""
    data = _get_github_release_data()
    if not data:
        logger.error("Failed to fetch latest release information")
        return False

    zip_url = data.get("zipball_url")
    if not zip_url:
        logger.error("No ZIP file found in latest release")
        return False

    version = data.get('tag_name', 'unknown')
    logger.info(f"Reverting to stable release {version} from {zip_url}")
    if not _download_and_extract_update(zip_url):
        logger.error("Revert to stable release failed")
        return False

    configPlugin.beta = False
    configPlugin.dumpConfig()
    logger.info(f"Reverted to stable release {version}. Restart required.")

    return True


def check_prerelease_available():
    """Check if a pre-release is available and newer than current version"""
    data = _get_github_prerelease_data()
    if not data:
        return None

    try:
        if version_newer(data['tag_name'], configPlugin.version):
            return data['tag_name']

        return None
    except Exception:
        logger.exception('Error checking pre-release version')
        return None


def checkVersion():
    """Check if plugin update is available. Returns: -1=Error, 0=Current, 1=Update available"""
    data = _get_github_release_data()
    if not data:
        return -1

    try:
        latest = data['tag_name']
        logger.info(f'version_check current={configPlugin.version} latest={latest}')

        return 1 if version_newer(latest, configPlugin.version) else 0
    except Exception:
        logger.exception('Error parsing version data')
        return -1


def parse_version(tag):
    """'v5.0.1-beta2' -> ((5, 0, 1), 0, (2,)): sortable, a release after its pre-releases.

    Trailing zeros are dropped, so v5.0 and v5.0.0 are the same. Old five-part tags
    (v0.4.400.4.000) parse the same way. Raises ValueError for a tag with no number.
    """
    match = TAG_PATTERN.fullmatch(tag or '')
    if not match:
        raise ValueError(f"not a version tag: {tag!r}")

    release = [int(part) for part in match.group(1).split('.')]
    while release and release[-1] == 0:
        release.pop()
    suffix = match.group(2)
    if not suffix:
        return (tuple(release), 1, ())

    pre = tuple(int(part) for part in re.findall(r'\d+', suffix))

    return (tuple(release), 0, pre)


def version_newer(latest, current):
    """Whether tag `latest` is a later version than tag `current`. Raises ValueError."""
    return parse_version(latest) > parse_version(current)

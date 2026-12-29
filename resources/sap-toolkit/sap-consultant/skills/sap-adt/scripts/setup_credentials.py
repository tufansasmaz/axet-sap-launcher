#!/usr/bin/env python3
"""
SAP ADT Credential Setup
Interactive or programmatic setup of .conn_adt file
"""
import sys
import os
from pathlib import Path

# The console on a Turkish Windows machine is cp1254. Anything printed that is
# not plain ASCII kills the process there -- including text this file never sees
# in its own source, because a Turkish path or object name arrives through a
# variable. The work is finished by then, so the output lands on disk and the
# consultant still reads a traceback and reports the tool as broken.
# See scripts/test_skill_scripts.py for the three times this was found and
# locally fixed before it was made an invariant.
for _stream in (sys.stdout, sys.stderr):
    try:
        _stream.reconfigure(encoding="utf-8", errors="replace")
    except (AttributeError, ValueError):
        pass

# Add scripts directory to path for imports
scripts_dir = Path(__file__).parent
sys.path.insert(0, str(scripts_dir))

from sap_adt_lib import (
    set_session_credentials,
    clear_session_credentials,
    get_conn_path,
    check_sap_config,
    validate_sap_config
)


def setup_credentials_interactive():
    """
    Interactive setup - prompt user for credentials one by one.
    Sets credentials as session environment variables (no file created).
    """
    print("\n" + "=" * 70)
    print("  SAP ADT Credential Setup (Session Mode)")
    print("=" * 70)
    print("\nPlease provide your SAP ADT connection details:\n")

    sap_url = input("SAP URL (e.g., https://server.com:44300): ").strip()
    if not sap_url:
        print("[ERROR] SAP URL is required")
        return False

    sap_user = input("SAP Username: ").strip()
    if not sap_user:
        print("[ERROR] SAP Username is required")
        return False

    sap_password = input("SAP Password: ").strip()
    if not sap_password:
        print("[ERROR] SAP Password is required")
        return False

    sap_client = input("SAP Client (e.g., 100): ").strip()
    if not sap_client:
        print("[ERROR] SAP Client is required")
        return False

    sap_language = input("SAP Language (default: EN): ").strip() or "EN"

    print("\n" + "-" * 70)
    print("Setting session credentials...")
    print("-" * 70)

    result = set_session_credentials(sap_url, sap_user, sap_password, sap_client, sap_language)

    if result['success']:
        print("\n[OK] Session credentials set successfully")
        print("\nNOTE: Credentials are valid for this session only")
        print("      They are NOT saved to disk and will be cleared when the session ends")
        print("\nYou can now use SAP ADT operations.")
        return True
    else:
        print(f"\n[ERROR] {result['message']}")
        return False


def setup_credentials_from_dict(credentials: dict):
    """
    Programmatic setup - accept credentials as a dictionary.
    This is designed for LLM agent usage.
    Sets credentials as session environment variables (no file created).

    Args:
        credentials: dict with keys:
            - url: SAP server URL
            - user: SAP username
            - password: SAP password
            - client: SAP client number
            - language: (optional) SAP language code, defaults to 'EN'

    Returns:
        dict with keys:
            - success: bool
            - message: str
            - error: str or None

    Example:
        credentials = {
            "url": "https://sap-server.com:44300",
            "user": "DEVELOPER",
            "password": "secret123",
            "client": "100",
            "language": "EN"
        }
        result = setup_credentials_from_dict(credentials)
    """
    required_fields = ['url', 'user', 'password', 'client']
    missing = [f for f in required_fields if f not in credentials or not credentials[f]]

    if missing:
        return {
            'success': False,
            'message': 'Missing required fields',
            'error': f'Missing required fields: {", ".join(missing)}'
        }

    sap_url = credentials['url']
    sap_user = credentials['user']
    sap_password = credentials['password']
    sap_client = credentials['client']
    sap_language = credentials.get('language', 'EN')

    result = set_session_credentials(sap_url, sap_user, sap_password, sap_client, sap_language)

    return {
        'success': result['success'],
        'message': result['message'] if result['success'] else 'Failed to set credentials',
        'error': None if result['success'] else result['message']
    }


def show_current_config():
    """Show current SAP configuration status."""
    print("\n" + "=" * 70)
    print("  Current SAP Configuration")
    print("=" * 70)

    status = check_sap_config()

    print(f"\n.conn_adt location: {status['conn_path']}")
    print(f"File exists: {status['conn_exists']}")
    print(f"Configured: {status['configured']}")
    from sapgui_landscape import read_kv
    values = read_kv(Path(status['conn_path']))
    for key in SHOWN_KEYS:
        print(f"{key}: {values.get(key) or '(not set)'}")

    if status['missing']:
        print(f"\nMissing fields: {', '.join(status['missing'])}")

    if status['placeholders']:
        print(f"Fields with placeholders: {', '.join(status['placeholders'])}")

    if status['configured']:
        print("\n[OK] SAP credentials are configured and ready to use")
    else:
        print("\n[WARNING] SAP credentials need to be configured")


# Never through an argument: it lands in the transcript and in the process list.
SECRET_WORDS = ("PASSWORD", "PASSWD", "SECRET", "TOKEN", "PRIVATE")
# The write gate's own settings. A person changes them, not a command an agent runs.
GUARD_KEYS = ("ADT_SAP_TIER", "ADT_READONLY")
TEMPLATE_KEYS = ("ADT_SAP_URL", "ADT_SAP_USER", "ADT_SAP_PASSWORD", "ADT_SAP_CLIENT", "ADT_SAP_LANGUAGE")
SHOWN_KEYS = ("ADT_SAP_URL", "ADT_SAP_USER", "ADT_SAP_CLIENT", "ADT_SAP_LANGUAGE", "ADT_SAP_TIER")


def set_values(pairs, project):
    """(ok, message): write KEY=VALUE pairs into the project's .conn_adt.

    aXet.code's file tools refuse the file (.axetcode-denylist), so this is how an agent
    creates it or changes one line without seeing the password. A new file gets empty user
    and password lines for the person to fill; every other line of an existing one stays.
    """
    from sapgui_landscape import merge_kv, read_kv
    path = Path(project) / ".conn_adt"
    current = read_kv(path)
    new = {}
    for pair in pairs:
        key, sep, value = pair.partition("=")
        key, value = key.strip().upper(), value.strip()
        if not sep or not key.replace("_", "").isalnum() or "\n" in value or "\r" in value:
            return False, f"not KEY=VALUE on one line: {key or pair[:20]}"
        if any(w in key for w in SECRET_WORDS):
            return False, f"{key} is a secret: the person types it into the file, never an argument"
        if key in GUARD_KEYS and path.is_file() and current.get(key) != value:
            return False, f"{key} decides whether this system can be written to: the person changes it in the file"
        new[key] = value
    old_url = current.get("ADT_SAP_URL", "")
    if old_url and new.get("ADT_SAP_URL", old_url).rstrip("/") != old_url.rstrip("/"):
        return False, ("another address can be another system, with another tier: use the launcher's Project "
                       "Settings or sapgui_landscape.py --connect <SID> --tier <DEV|QA|PRD>")
    if not path.is_file():
        new = {**{k: "" for k in TEMPLATE_KEYS}, "ADT_SAP_LANGUAGE": "EN", **new}
    path.write_text(merge_kv(path, new, "set by setup_credentials.py"), encoding="utf-8")
    empty = [k for k in ("ADT_SAP_USER", "ADT_SAP_PASSWORD") if not read_kv(path).get(k)]
    todo = f" The person still fills {' and '.join(empty)} in the file." if empty else ""
    return True, f"wrote {', '.join(k for k in new if new[k])} to {path}.{todo} Restart the ADT server."


def test_connection():
    """Test current SAP connection."""
    print("\n" + "=" * 70)
    print("  Testing SAP Connection")
    print("=" * 70)

    is_valid, error_msg = validate_sap_config()

    if not is_valid:
        print(error_msg)
        return False

    # Import here to avoid circular dependency
    from sap_client import SAPClient

    try:
        client = SAPClient()
        result = client.check_logon()

        if result:
            print("\n[OK] SAP connection successful!")
            print("You can now use SAP ADT operations.")
            return True
        else:
            print("\n[FAIL] SAP connection failed")
            print("Please check your credentials and try again.")
            return False
    except Exception as e:
        print(f"\n[ERROR] Connection test failed: {e}")
        return False


if __name__ == '__main__':
    import argparse

    parser = argparse.ArgumentParser(
        description='SAP ADT Credential Setup',
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""
Examples:
  # Interactive setup
  python setup_credentials.py

  # Show current configuration
  python setup_credentials.py --show

  # Create .conn_adt without the user and password, or change one setting of it
  python setup_credentials.py --cwd <project> --set ADT_SAP_URL=https://server.com:44300 --set ADT_SAP_CLIENT=100

  # Test connection
  python setup_credentials.py --test

  # Setup from JSON (for LLM usage)
  python setup_credentials.py --json '{"url":"https://server.com:44300","user":"ME","password":"pass","client":"100"}'
        """
    )

    parser.add_argument('--show', action='store_true',
                       help='Show current configuration status')
    parser.add_argument('--test', action='store_true',
                       help='Test SAP connection')
    parser.add_argument('--json', type=str,
                       help='Setup from JSON string (for LLM agent usage)')
    parser.add_argument('--set', action='append', metavar='KEY=VALUE', default=[],
                       help='Write one setting to .conn_adt (repeat it); never a password')
    parser.add_argument('--cwd', type=str,
                       help='Working directory containing .conn_adt')

    args = parser.parse_args()

    # Set explicit working directory if provided
    if args.cwd:
        from sap_adt_lib import set_explicit_working_dir
        set_explicit_working_dir(args.cwd)

    if args.set:
        ok, message = set_values(args.set, args.cwd or os.environ.get('ADT_CWD') or os.getcwd())
        print(("[OK] " if ok else "[ERROR] nothing written: ") + message)
        sys.exit(0 if ok else 1)
    elif args.show:
        show_current_config()
    elif args.test:
        test_connection()
    elif args.json:
        import json
        try:
            credentials = json.loads(args.json)
            result = setup_credentials_from_dict(credentials)

            if result['success']:
                print(f"\n[OK] Credentials saved to: {result['conn_path']}")
                print("\nTesting connection...")
                if test_connection():
                    print("\n[SUCCESS] Setup complete and connection verified!")
            else:
                print(f"\n[ERROR] {result['error']}")
        except json.JSONDecodeError as e:
            print(f"\n[ERROR] Invalid JSON: {e}")
        except Exception as e:
            print(f"\n[ERROR] {e}")
    else:
        # Default: interactive setup
        if setup_credentials_interactive():
            print("\nTesting connection...")
            test_connection()

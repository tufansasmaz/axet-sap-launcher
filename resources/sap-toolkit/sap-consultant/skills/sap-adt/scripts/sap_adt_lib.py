#!/usr/bin/env python3
"""
SAP ADT API Library
Common functions for SAP ADT (ABAP Development Tools) API operations
"""
import html
import re
import time
import xml.etree.ElementTree as ET
import requests
import base64
import os
import json
import sys
from pathlib import Path
from typing import Optional, Dict, Any
from xml.sax.saxutils import escape as xml_escape
from urllib.parse import quote, unquote
from urllib3.exceptions import InsecureRequestWarning
from dotenv import load_dotenv
from object_types import adt_name

# Ensure scripts directory is in path for imports
_scripts_dir = Path(__file__).parent
if str(_scripts_dir) not in sys.path:
    sys.path.insert(0, str(_scripts_dir))

# NTT Studio uyarlamasi: Basic Auth baytlarini SAP'in kod sayfasiyla uretir.
# Auth provider'lardan BAGIMSIZ import ediliyor -- asagidaki try/except basarisiz
# olsa bile basic auth yedek yolu bu fonksiyona bagli.
from credential_charset import encode_basic_credentials

# Import auth providers for BTP cloud support
try:
    from auth.i_auth_provider import IAuthProvider
    from auth.basic_auth_provider import BasicAuthProvider
    from auth.jwt_auth_provider import JWTAuthProvider
    from auth.service_key_auth_provider import ServiceKeyAuthProvider
    from auth.saml_auth_provider import SAMLAuthProvider, detect_saml_system
    from auth import create_auth_provider
    AUTH_PROVIDERS_AVAILABLE = True
except ImportError:
    # If auth providers are not available, fall back to basic auth
    AUTH_PROVIDERS_AVAILABLE = False
    detect_saml_system = lambda x: False
    IAuthProvider = None  # type: ignore
    BasicAuthProvider = None  # type: ignore
    JWTAuthProvider = None  # type: ignore
    ServiceKeyAuthProvider = None  # type: ignore
    SAMLAuthProvider = None  # type: ignore
    create_auth_provider = None  # type: ignore

# Suppress SSL warnings for self-signed certs (default: verify=false)
if os.getenv('ADT_SAP_SSL_VERIFY', 'false').lower() not in ('true', '1', 'yes'):
    requests.packages.urllib3.disable_warnings(category=InsecureRequestWarning)


# =============================================================================
# Custom Exception Classes
# =============================================================================


def _sap_said(text):
    """SAP's own words in an ADT exception body: ' SAP said: <message> (<MSGID><MSGNO>)'.

    Empty when the body carries neither. The activation errors used to drop the body
    (a 400 pre-audit said only "HTTP 400"), and the lock texts were the kit's guess with
    no trace of what SAP had answered (NR4, 2026-12-15: "second LIVE session" with SM12
    empty) -- so a wrong guess could not be told from a right one.
    """
    text = text or ''
    own = re.search(r'<message[^>]*>([^<]+)</message>', text)
    # Both spellings occur: T100KEY-MSGID/-MSGNO, and T100KEY-ID/-NO on an editor
    # lock (EU510, NS4 2026-12-15).
    msg_id = re.search(r'<entry key=["\']T100KEY-(?:MSG)?ID["\']>([^<]*)</entry>', text)
    msg_no = re.search(r'<entry key=["\']T100KEY-(?:MSG)?NO["\']>([^<]*)</entry>', text)
    key = ''.join(x.group(1).strip() for x in (msg_id, msg_no) if x)
    if not own and not key:
        return ''
    return (' SAP said: ' + (own.group(1).strip() if own else '(no message text)')
            + (' (%s)' % key if key else ' (no T100 key)'))


def _adt_reason(response):
    """SAP's own reason for refusing an ADT request, in one line.

    ADT wraps the useful sentence in <message> (or <faultstring> for classic ABAP
    exceptions) and buries it under 300 characters of namespace declarations. Two
    very different refusals arrive with the same HTTP status, so the sentence is the
    only thing that tells them apart:
      * "CSRF token validation failed"        -> stale token; refetch and retry
      * "user X is already editing <object>"  -> a real edit lock; SE37/SM12
    Returns a short, already-trimmed string; never raises.
    """
    try:
        body = getattr(response, 'text', '') or ''
        return (adt_reason_from_text(body)
                or f'HTTP {getattr(response, "status_code", "?")}')
    except Exception:
        return f'HTTP {getattr(response, "status_code", "?")}'


def adt_reason_from_text(body: str) -> str:
    """The same extraction, on a body we already hold rather than a response.

    Split out so SAPADTError can run it over the response_text it was handed.
    Until 2026-09-03 that text was captured on every raise and shown by nothing:
    __str__ returned "[400] Failed to run query" whether the SQL had a typo, the
    table did not exist, or the user lacked the authorisation -- and the sentence
    that told them apart was sitting in the exception the whole time.

    Two things fight for the same 500 characters, which is why the plain-text
    fallback is trimmed to the END rather than the start: SAP's XML envelope is
    ~200 characters of namespace declarations, and its HTML error page opens with
    a stylesheet, so the first few hundred characters of either are furniture.
    """
    import re as _r
    from html import unescape as _u
    if not body:
        return ''
    m = (_r.search(r'<(?:\w+:)?message[^>]*>(.*?)</(?:\w+:)?message>', body, _r.S)
         or _r.search(r'<(?:\w+:)?faultstring[^>]*>(.*?)</(?:\w+:)?faultstring>', body, _r.S)
         or _r.search(r'<(?:\w+:)?localizedMessage[^>]*>(.*?)</(?:\w+:)?localizedMessage>', body, _r.S))
    if m:
        return ' '.join(_u(m.group(1)).split())[:300]
    # No envelope: strip tags, drop CSS/script, and keep the sentence.
    text = _r.sub(r'<(script|style)[^>]*>.*?</\1>', ' ', body, flags=_r.S | _r.I)
    # A tag left unterminated by the capture cut. SAP's HTML error page embeds
    # its logo as a base64 data: URI, and the 4000-character capture lands in the
    # middle of it -- so `<[^>]+>` finds no closing bracket, leaves the fragment
    # alone, and 300 characters of base64 become the error message. Drop the
    # dangling fragment before stripping the well-formed tags around it.
    text = _r.sub(r'<[^>]*$', ' ', text)
    text = _r.sub(r'<[^>]+>', ' ', text)
    # Belt: any data: URI that survived (an attribute the tag stripper missed).
    text = _r.sub(r'data:[^\s"\']{40,}', ' ', text)
    return ' '.join(text.split())[:300]


def _no_resend_retry_class():
    """urllib3's Retry, minus one case: a request that reached SAP and then timed out
    waiting for the answer is never sent again (2026-11-25).

    `total=3` with POST/PUT allowed resent a read timeout three times. An ATC run on a
    package takes longer than the 60 s default, so every ATC was started four times on
    SAP, held the project's one session for four minutes (every other call meanwhile got
    sap_session_busy) and failed anyway. For a write it is worse: the first attempt may
    have saved. A connect failure (nothing sent) and 429/502/503/504 are still retried.

    A connection that drops is sent again, because a stale keep-alive looks the same -- but
    not the POST that creates a transport request (2026-12-23): SAP may have made it, and
    every repeat is one more request. DDIC creates may repeat: a name exists only once."""
    from urllib3.exceptions import ProtocolError, ReadTimeoutError
    from urllib3.util.retry import Retry

    class NoResendAfterTimeout(Retry):
        def increment(self, method=None, url=None, response=None, error=None,
                      _pool=None, _stacktrace=None):
            if isinstance(error, ReadTimeoutError):
                raise error
            if (isinstance(error, ProtocolError) and str(method).upper() == 'POST'
                    and str(url).split('?')[0].endswith(('/cts/transportrequests', '/cts/transports'))):
                raise error
            return super().increment(method, url, response=response, error=error,
                                     _pool=_pool, _stacktrace=_stacktrace)

    return NoResendAfterTimeout


_NoResendAfterTimeout = _no_resend_retry_class()


# Source URLs whose PUT goes without If-Match: see set_object_source().
DDIC_SOURCE_NO_ETAG = re.compile(r"/sap/bc/adt/ddic/(?:tables|structures)/[^/]+/source/main$")


class SAPADTError(Exception):
    """Base exception for all SAP ADT errors"""

    def __init__(self, message, status_code=None, response_text=None, endpoint=None, **kwargs):
        self.message = message
        self.status_code = status_code
        self.response_text = response_text
        self.endpoint = endpoint
        super().__init__(self.message)

    def __str__(self):
        """Our label AND what SAP actually said, when the two differ.

        The label alone is a category ("Failed to run query", "Failed to create
        CLAS/OC"), and several unrelated refusals share one. SAP's own sentence
        is the part that tells the consultant what to change, and it was being
        captured into response_text on every raise and printed nowhere -- which
        is what a bare "provider error" looks like from the inside. Measured on
        NS4 2026-09-03: a mistyped WHERE clause and a non-existent table both
        reported "[400] Failed to run query" while the body held
        '"WHEREE" is invalid here (due to grammar). ADT_DATAPREVIEW_MSG 004'.

        Suppressed when SAP adds nothing: an empty body, or a sentence already
        contained in the label (the CSRF path raises with SAP's own words).
        """
        head = f"[{self.status_code}] {self.message}" if self.status_code else self.message
        try:
            reason = adt_reason_from_text(self.response_text or '')
        except Exception:
            reason = ''
        if reason and reason.lower() not in (self.message or '').lower():
            return f"{head} — SAP: {reason}"
        return head


class SAPConnectionError(SAPADTError):
    """Error connecting to SAP system"""
    maybe_done = False      # True: SAP had the request and may have carried it out; check before a repeat


class SAPSessionExpiredError(SAPConnectionError):
    """SAP answered a source read with its sign-in page (2026-12-10).

    Not an authentication failure: no password was tried, so it does not latch the
    auth breaker. The caller must not treat the body as source -- a backup taken
    with --out held the IdP page, and pushing that backup back would have sent it."""
    pass


class SAPSessionLostError(SAPConnectionError):
    """SAP answered HTTP 400 "Session not found": it does not know the session we named.

    The network and the password are fine, and SAP did not run the request."""
    pass


# SAP's web server on a request that names a session it does not have (HTTP 400).
_SESSION_LOST = re.compile(r'session\s+(?:not\s+found|timed\s+out|no\s+longer\s+exists)', re.I)


class SAPAuthenticationError(SAPADTError):
    """Authentication failed (401/403)"""
    pass


class SAPObjectNotFoundError(SAPADTError):
    """Object not found (404)"""
    pass


class SAPObjectExistsError(SAPADTError):
    """Object already exists"""
    pass


class SAPLockError(SAPADTError):
    """Object is locked by another user"""

    def __init__(self, message, lock_owner=None, **kwargs):
        super().__init__(message, **kwargs)
        self.lock_owner = lock_owner


class SAPActivationError(SAPADTError):
    """Object activation failed"""

    def __init__(self, message, errors=None, **kwargs):
        super().__init__(message, **kwargs)
        self.errors = errors or []


class SAPValidationError(SAPADTError):
    """Invalid input or configuration"""
    pass


class SAPTransportError(SAPADTError):
    """Transport-related error"""
    pass


def parse_sap_error(response):
    """
    Parse SAP ADT error response and return appropriate exception.

    Args:
        response: requests.Response object

    Returns:
        Appropriate SAPADTError subclass instance
    """
    status = response.status_code
    text = response.text

    # Extract message from XML if possible
    message = text
    try:

        msg_match = re.search(r'<message[^>]*>([^<]+)</message>', text)
        if msg_match:
            message = msg_match.group(1)
    except Exception:  # audit: empty-ok only the message text is extracted; the raw text stays
        pass

    # Map status codes to exception types
    if status == 401:
        return SAPAuthenticationError(
            "Authentication failed. Check SAP_USER and SAP_PASSWORD.",
            status_code=status, response_text=text
        )
    elif status == 403:
        if 'locked' in text.lower():
            # Try to extract lock owner
            owner = None
            try:
        
                owner_match = re.search(r'locked by[:\s]+(\w+)', text, re.IGNORECASE)
                if owner_match:
                    owner = owner_match.group(1)
            except Exception:  # audit: empty-ok only the message text is extracted; the raw text stays
                pass
            return SAPLockError(
                f"Object is locked by another user{': ' + owner if owner else ''}",
                lock_owner=owner, status_code=status, response_text=text
            )
        return SAPAuthenticationError(
            f"Access denied: {message}",
            status_code=status, response_text=text
        )
    elif status == 404:
        return SAPObjectNotFoundError(
            f"Object not found: {message}",
            status_code=status, response_text=text
        )
    elif status == 400:
        if 'already exist' in text.lower():
            return SAPObjectExistsError(
                f"Object already exists: {message}",
                status_code=status, response_text=text
            )
        return SAPValidationError(
            f"Invalid request: {message}",
            status_code=status, response_text=text
        )
    elif status == 500:
        return SAPADTError(
            f"Server error: {message}",
            status_code=status, response_text=text
        )
    else:
        return SAPADTError(
            f"Request failed: {message}",
            status_code=status, response_text=text
        )


# =============================================================================
# Utility Functions
# =============================================================================

def retry_on_failure(max_retries=3, delay=1, backoff=2, exceptions=(Exception,)):
    """
    Decorator to retry a function on failure.

    Args:
        max_retries: Maximum number of retry attempts
        delay: Initial delay between retries (seconds)
        backoff: Multiplier for delay after each retry
        exceptions: Tuple of exception types to catch

    Usage:
        @retry_on_failure(max_retries=3, exceptions=(SAPConnectionError,))
        def some_api_call():
            ...
    """

    from functools import wraps

    def decorator(func):
        @wraps(func)
        def wrapper(*args, **kwargs):
            current_delay = delay
            last_exception = None

            for attempt in range(max_retries):
                try:
                    return func(*args, **kwargs)
                except exceptions as e:
                    last_exception = e
                    if attempt < max_retries - 1:
                        time.sleep(current_delay)
                        current_delay *= backoff

            raise last_exception

        return wrapper
    return decorator


def validate_object_name(name, object_type='class'):
    """
    Validate SAP object name follows naming conventions.

    Args:
        name: Object name to validate
        object_type: Type of object ('class', 'table', 'structure', etc.)

    Raises:
        SAPValidationError if name is invalid
    """
    if not name:
        raise SAPValidationError("Object name cannot be empty")

    name_upper = name.upper()

    # Check length (max 30 characters for most objects)
    if len(name) > 30:
        raise SAPValidationError(f"Object name '{name}' exceeds 30 characters")

    # Check for valid characters (alphanumeric and underscore)

    if not re.match(r'^[A-Z][A-Z0-9_]*$', name_upper):
        raise SAPValidationError(
            f"Object name '{name}' must start with a letter and contain only "
            "letters, numbers, and underscores"
        )

    # Class names should follow ZCL_/YCL_ or {PACKAGE}_CL_ naming
    if object_type and object_type.lower() == 'class':
        if name_upper.startswith(('ZCL_', 'YCL_')) or '_CL_' in name_upper:
            return True
        if name_upper.startswith(('ZCL', 'YCL')) or '_CL' in name_upper:
            raise SAPValidationError(
                f"Class name '{name}' must use ZCL_/YCL_ or *_CL_ prefix"
            )

    # Check for customer namespace (Z or Y prefix)
    if not name_upper.startswith(('Z', 'Y')):
        raise SAPValidationError(
            f"Object name '{name}' must start with Z or Y (customer namespace)"
        )

    return True


def validate_package_name(package):
    """
    Validate SAP package name.

    Args:
        package: Package name to validate

    Raises:
        SAPValidationError if package name is invalid
    """
    if not package:
        raise SAPValidationError("Package name cannot be empty")

    package_upper = package.upper()

    if package != package_upper:
        raise SAPValidationError(
            f"Package name '{package}' must be uppercase"
        )

    # Check for valid characters

    if not re.match(r'^[A-Z$][A-Z0-9_$]*$', package_upper):
        raise SAPValidationError(
            f"Package name '{package}' contains invalid characters"
        )

    return True


# =============================================================================
# Environment and Configuration
# =============================================================================

# Module-level variable to store explicit working directory (set via --cwd)
# This is checked BEFORE searching for .conn_adt
_explicit_working_dir = None

# What the loaded .conn_adt put in the environment: {key: (value before, value from the file)}.
_from_conn_file = {}


def _load_conn_env(override=False):
    """Load conn_path into the environment, first taking out what the file before it put there.

    A key the second file does not have (auth type, cookie file, language, tier) otherwise
    kept the first system's value (2026-12-22). Only a value that is still the file's own is
    taken out: what the person's environment or this process set stays."""
    for key, (before, value) in _from_conn_file.items():
        if os.environ.get(key) != value:
            continue
        if before is None:
            del os.environ[key]
        else:
            os.environ[key] = before
    _from_conn_file.clear()
    if conn_path.exists():
        had = dict(os.environ)
        load_dotenv(dotenv_path=conn_path, override=override)
        _from_conn_file.update({k: (had.get(k), v) for k, v in os.environ.items() if had.get(k) != v})


def set_explicit_working_dir(path: str) -> None:
    """
    Set an explicit working directory for finding .conn_adt.

    This should be called before any SAP operations if you want to override
    the automatic directory discovery. Useful when scripts are run from
    plugin cache directories.

    Args:
        path: Path to the directory containing .conn_adt

    Example:
        set_explicit_working_dir('C:\\Users\\project\\folder')
    """
    global _explicit_working_dir, conn_path, ADT_SAP_URL, ADT_SAP_USER, ADT_SAP_PASSWORD, ADT_SAP_CLIENT, ADT_SAP_LANGUAGE

    _explicit_working_dir = Path(path).resolve()

    # Re-discover and reload .conn_adt from the new location
    conn_path = find_conn_file()

    # Clear and reload environment variables
    ADT_SAP_URL = None
    ADT_SAP_USER = None
    ADT_SAP_PASSWORD = None
    ADT_SAP_CLIENT = None
    ADT_SAP_LANGUAGE = 'EN'

    if not conn_path.exists():
        _load_conn_env()   # nothing to read, but the previous file's values must go
    else:
        # override=True is load-bearing. os.environ already holds whatever the
        # FIRST .conn_adt put there -- module import, or an earlier switch -- and
        # python-dotenv's default (override=False) leaves those values in place.
        # Without it this function re-points conn_path to the new file and then
        # reads the OLD credentials back out of os.environ: the caller asks for
        # system A and silently gets system B. Measured 2026-08-11 pointing at a
        # source system and reaching the target instead, which in a cross-system
        # transfer is the wrong-system write this whole engine guards against.
        _load_conn_env(override=True)
        ADT_SAP_URL = os.getenv('ADT_SAP_URL')
        ADT_SAP_USER = os.getenv('ADT_SAP_USER')
        ADT_SAP_PASSWORD = os.getenv('ADT_SAP_PASSWORD')
        ADT_SAP_CLIENT = os.getenv('ADT_SAP_CLIENT')
        ADT_SAP_LANGUAGE = os.getenv('ADT_SAP_LANGUAGE', 'EN')


def get_explicit_working_dir() -> Optional[Path]:
    """
    Get the explicit working directory if set.

    Returns:
        Path to explicit working directory, or None if not set
    """
    return _explicit_working_dir


def find_conn_file():
    """Find .conn_adt file for SAP ADT credentials.

    Uses .conn_adt (not .env) to avoid conflicts with other tools that use
    generic SAP_* environment variables. All variables are prefixed with ADT_
    to ensure isolation.

    IMPORTANT: The .conn_adt file should be in the directory where Claude Code is opened.
    This supports folder structures like:
        sap_work/
          client_a/.conn_adt  (credentials for client A)
          client_b/.conn_adt  (credentials for client B)

    NOTE: Some runners set PWD to the plugin's scripts folder even when your real
    working directory is your project folder. We therefore search multiple candidate
    working directories and pick the first one that actually contains a .conn_adt.

    Returns: Path to .conn_adt file (may not exist yet - will be created with template)
    """

    # CRITICAL: If explicit working directory was set, use it FIRST
    if _explicit_working_dir:
        conn_file = _explicit_working_dir / '.conn_adt'
        if conn_file.exists():
            return conn_file
        # Return the path even if it doesn't exist (for template creation)
        return conn_file

    def iter_candidate_dirs():
        # CRITICAL: Check environment variables that point to Claude Code's working directory FIRST
        # These are set by Claude Code to indicate the real project directory
        for env_var in ['CLAUDE_CWD', 'INIT_CWD', 'COPILOT_CWD']:
            value = os.getenv(env_var)
            if value:
                p = Path(value)
                if p.exists():
                    yield p.resolve()

        # Use the process working directory (where Claude Code was opened)
        # This should be the user's project directory, NOT the plugin scripts directory
        cwd = Path.cwd().resolve()

        # If cwd is inside a plugin cache or scripts directory, it's likely wrong
        # (happens when skill uses 'cd' before running the script)
        # In that case, try to find a better parent directory
        if '.claude' in str(cwd) or 'plugins' in str(cwd):
            # Look for parent directories that might contain .conn_adt
            # Search up to 5 levels up
            for i in range(1, 6):
                parent = cwd.parents[i-1] if len(cwd.parents) >= i else None
                if parent and (parent / '.conn_adt').exists():
                    yield parent.resolve()
                    break

        yield cwd

        # PWD last (often incorrect on Windows)
        value = os.getenv('PWD')
        if value:
            p = Path(value)
            if p.exists():
                yield p.resolve()

    for base_dir in iter_candidate_dirs():
        conn_file = base_dir / '.conn_adt'
        if conn_file.exists():
            return conn_file

    # Default create location: the actual process cwd (not PWD)
    return Path.cwd().resolve() / '.conn_adt'


# Find .conn_adt file path in user's project (not plugin directory)
conn_path = find_conn_file()

# Load .conn_adt if it exists (uses ADT_ prefixed variables to avoid conflicts)
_load_conn_env()

# SAP Connection Configuration - uses ADT_ prefix to avoid conflicts with other SAP tools
# These will ONLY be set if loaded from .conn_adt file, not from system environment
ADT_SAP_URL = os.getenv('ADT_SAP_URL')
ADT_SAP_USER = os.getenv('ADT_SAP_USER')
ADT_SAP_PASSWORD = os.getenv('ADT_SAP_PASSWORD')
ADT_SAP_CLIENT = os.getenv('ADT_SAP_CLIENT')
ADT_SAP_LANGUAGE = os.getenv('ADT_SAP_LANGUAGE', 'EN')

# SAP BTP Cloud Configuration
ADT_BTP_SERVICE_KEY_PATH = os.getenv('ADT_BTP_SERVICE_KEY_PATH')  # Path to service key JSON file
ADT_BTP_AUTH_TYPE = os.getenv('ADT_BTP_AUTH_TYPE', 'basic')  # 'basic', 'jwt', or 'service_key'


def get_conn_path():
    """Return the path where .conn_adt should be located."""
    return conn_path


def debug_conn_discovery():
    """
    Debug function to show where .conn_adt was found and what was loaded.
    Useful for diagnosing credential issues.

    Returns:
        dict with debug information
    """
    return {
        'conn_path': str(conn_path),
        'conn_exists': conn_path.exists() if conn_path else False,
        'working_dir_sources': {
            'CLAUDE_CWD': os.getenv('CLAUDE_CWD'),
            'INIT_CWD': os.getenv('INIT_CWD'),
            'PWD': os.getenv('PWD'),
            'cwd()': str(Path.cwd()),
        },
        'loaded_config': {
            'ADT_SAP_URL': ADT_SAP_URL,
            'ADT_SAP_USER': ADT_SAP_USER,
            'ADT_SAP_PASSWORD': '***' if ADT_SAP_PASSWORD else None,
            'ADT_SAP_CLIENT': ADT_SAP_CLIENT,
        }
    }


def check_sap_config():
    """
    Check SAP configuration status.

    Supports both On-Premise (basic auth) and BTP Cloud (service key) configurations.

    Returns:
        dict with keys:
        - 'configured': bool - True if valid config exists
        - 'conn_exists': bool - True if .conn_adt file exists
        - 'conn_path': str - Path where .conn_adt is/should be
        - 'missing': list - Missing required fields
        - 'placeholders': list - Fields with placeholder values
        - 'auth_type': str - 'basic', 'service_key', or None
    """
    placeholder_values = [
        'your-sap-server.com', 'YOUR_USERNAME', 'YOUR_PASSWORD',
        'https://your-sap-server.com:44300'
    ]

    # Check for BTP service key configuration
    service_key_path = os.getenv('ADT_BTP_SERVICE_KEY_PATH')
    auth_type = os.getenv('ADT_BTP_AUTH_TYPE', '').lower()

    # Determine auth type
    if service_key_path:
        auth_type = 'service_key'
        # Check if service key file exists
        sk_path = Path(service_key_path)
        if not sk_path.is_absolute() and conn_path:
            sk_path = conn_path.parent / service_key_path

        if sk_path.exists():
            # Service key exists - validate URL
            if not ADT_SAP_URL:
                return {
                    'configured': False,
                    'conn_exists': conn_path.exists(),
                    'conn_path': str(conn_path),
                    'missing': ['ADT_SAP_URL'],
                    'placeholders': [],
                    'auth_type': 'service_key'
                }
            # Service key auth is valid
            return {
                'configured': True,
                'conn_exists': conn_path.exists(),
                'conn_path': str(conn_path),
                'missing': [],
                'placeholders': [],
                'auth_type': 'service_key'
            }

    # Basic auth configuration (default)
    config = {
        'ADT_SAP_URL': ADT_SAP_URL,
        'ADT_SAP_USER': ADT_SAP_USER,
        'ADT_SAP_PASSWORD': ADT_SAP_PASSWORD,
        'ADT_SAP_CLIENT': ADT_SAP_CLIENT
    }

    missing = []
    placeholders = []

    for key, value in config.items():
        if not value:
            missing.append(key)
        elif any(pv in str(value) for pv in placeholder_values):
            placeholders.append(key)

    return {
        'configured': len(missing) == 0 and len(placeholders) == 0,
        'conn_exists': conn_path.exists(),
        'conn_path': str(conn_path),
        'missing': missing,
        'placeholders': placeholders,
        'auth_type': 'basic'
    }


def create_conn_file(sap_url, sap_user, sap_password, sap_client, sap_language='EN'):
    """
    Create .conn_adt file with provided SAP credentials.

    Args:
        sap_url: SAP server URL (e.g., https://server.com:44300)
        sap_user: SAP username
        sap_password: SAP password
        sap_client: SAP client number (e.g., 100)
        sap_language: Language code (default: EN)

    Returns:
        str: Path to created .conn_adt file
    """
    conn_content = f"""# SAP ADT Connection Configuration
# Generated by ABAP Developer Plugin
# Uses ADT_ prefix to avoid conflicts with other SAP tools

ADT_SAP_URL={sap_url}
ADT_SAP_USER={sap_user}
ADT_SAP_PASSWORD={sap_password}
ADT_SAP_CLIENT={sap_client}
ADT_SAP_LANGUAGE={sap_language}
"""
    conn_path.write_text(conn_content)

    # Reload environment variables
    _load_conn_env(override=True)

    # Update module-level variables
    global ADT_SAP_URL, ADT_SAP_USER, ADT_SAP_PASSWORD, ADT_SAP_CLIENT, ADT_SAP_LANGUAGE
    ADT_SAP_URL = sap_url
    ADT_SAP_USER = sap_user
    ADT_SAP_PASSWORD = sap_password
    ADT_SAP_CLIENT = sap_client
    ADT_SAP_LANGUAGE = sap_language

    return str(conn_path)


def create_conn_template():
    """
    Create .conn_adt template file with placeholder values.

    Returns:
        str: Path to created .conn_adt file
    """
    template = """# SAP ADT Connection Configuration
# Please update these values with your SAP system credentials
# Uses ADT_ prefix to avoid conflicts with other SAP tools

# === On-Premise SAP System (Basic Auth) ===
ADT_SAP_URL=https://your-sap-server.com:44300
ADT_SAP_USER=YOUR_USERNAME
ADT_SAP_PASSWORD=YOUR_PASSWORD
ADT_SAP_CLIENT=100
ADT_SAP_LANGUAGE=EN

# === SAP BTP Cloud (Service Key Auth) ===
# For BTP cloud systems, use service key instead of username/password:
# 1. Download service key from your BTP subaccount (XSUAA)
# 2. Save it as a JSON file (e.g., .conn_btp_cloud.json)
# 3. Update ADT_BTP_SERVICE_KEY_PATH to point to that file
# ADT_BTP_SERVICE_KEY_PATH=.conn_btp_cloud.json
# ADT_BTP_AUTH_TYPE=service_key

# Optional: SSL certificate verification (default: false for self-signed certs)
# ADT_SAP_SSL_VERIFY=false
"""
    conn_path.write_text(template)
    return str(conn_path)


def validate_sap_config():
    """
    Validate SAP configuration and provide helpful error messages.
    If .conn_adt doesn't exist, creates a template file for the user to fill in.

    Returns:
        tuple: (is_valid: bool, error_message: str or None)
    """
    status = check_sap_config()

    if status['configured']:
        return True, None

    # If .conn_adt doesn't exist, create a template
    if not status['conn_exists']:
        create_conn_template()
        msg = f"\n[SAP ADT] Configuration Required!\n"
        msg += f"[SAP ADT] Created .conn_adt template at: {status['conn_path']}\n"
        msg += "\n[SAP ADT] Please configure your SAP connection:\n\n"
        msg += "For On-Premise SAP (Basic Auth):\n"
        msg += "  - ADT_SAP_URL: SAP server URL (e.g., https://server.com:44300)\n"
        msg += "  - ADT_SAP_USER: Your SAP username\n"
        msg += "  - ADT_SAP_PASSWORD: Your SAP password\n"
        msg += "  - ADT_SAP_CLIENT: SAP client number (e.g., 100)\n\n"
        msg += "For SAP BTP Cloud (Service Key):\n"
        msg += "  - ADT_SAP_URL: Your BTP system URL\n"
        msg += "  - ADT_BTP_SERVICE_KEY_PATH: Path to service key JSON file\n"
        msg += "  - ADT_BTP_AUTH_TYPE: service_key\n"
        msg += "\n[SAP ADT] Then retry your operation.\n"
        return False, msg

    # .conn_adt exists but has issues
    msg = f"\n[SAP ADT] Configuration Incomplete!\n"
    msg += f"[SAP ADT] .conn_adt location: {status['conn_path']}\n"
    msg += f"[SAP ADT] Auth type: {status.get('auth_type', 'unknown')}\n"

    if status['missing']:
        msg += f"[SAP ADT] Missing values: {', '.join(status['missing'])}\n"
    if status['placeholders']:
        msg += f"[SAP ADT] Placeholder values need updating: {', '.join(status['placeholders'])}\n"

    msg += "\n[SAP ADT] Please update your .conn_adt file with valid SAP credentials.\n"
    return False, msg


def set_session_credentials(sap_url, sap_user, sap_password, sap_client, sap_language='EN'):
    """
    Set SAP credentials as session environment variables.

    This allows credentials to be provided programmatically (e.g., by LLM agent)
    without creating a .conn_adt file. Credentials are valid for the current
    Python process only and are not persisted to disk.

    Args:
        sap_url: SAP server URL (e.g., https://server.com:44300)
        sap_user: SAP username
        sap_password: SAP password
        sap_client: SAP client number (e.g., 100)
        sap_language: Language code (default: EN)

    Returns:
        dict with keys:
            - success: bool
            - message: str

    Example:
        set_session_credentials(
            "https://sap.example.com:44300",
            "DEVELOPER",
            "secret123",
            "100"
        )
    """
    global ADT_SAP_URL, ADT_SAP_USER, ADT_SAP_PASSWORD, ADT_SAP_CLIENT, ADT_SAP_LANGUAGE

    try:
        # Set environment variables for current process
        os.environ['ADT_SAP_URL'] = sap_url
        os.environ['ADT_SAP_USER'] = sap_user
        os.environ['ADT_SAP_PASSWORD'] = sap_password
        os.environ['ADT_SAP_CLIENT'] = sap_client
        os.environ['ADT_SAP_LANGUAGE'] = sap_language

        # Update module-level variables
        ADT_SAP_URL = sap_url
        ADT_SAP_USER = sap_user
        ADT_SAP_PASSWORD = sap_password
        ADT_SAP_CLIENT = sap_client
        ADT_SAP_LANGUAGE = sap_language

        return {
            'success': True,
            'message': 'Session credentials set successfully'
        }
    except Exception as e:
        return {
            'success': False,
            'message': f'Failed to set session credentials: {str(e)}'
        }


def clear_session_credentials():
    """
    Clear session SAP credentials from environment.

    This removes the ADT_* environment variables from the current process.
    Useful for testing or when switching between different SAP systems.

    Returns:
        bool: True if credentials were cleared, False otherwise
    """
    global ADT_SAP_URL, ADT_SAP_USER, ADT_SAP_PASSWORD, ADT_SAP_CLIENT, ADT_SAP_LANGUAGE

    cleared = False

    for key in ['ADT_SAP_URL', 'ADT_SAP_USER', 'ADT_SAP_PASSWORD', 'ADT_SAP_CLIENT', 'ADT_SAP_LANGUAGE']:
        if key in os.environ:
            del os.environ[key]
            cleared = True

    # Reset module-level variables
    ADT_SAP_URL = None
    ADT_SAP_USER = None
    ADT_SAP_PASSWORD = None
    ADT_SAP_CLIENT = None
    ADT_SAP_LANGUAGE = 'EN'

    return cleared

    return False, msg


# ─── XML parsing helpers: ABAP Unit test runs + full-text code search ──────
# Module-level (no `self` needed) so they're independently unit-testable against
# saved fixture XML without spinning up a SAPADTClient.

def _local_tag(tag):
    """Strip a Clark-notation namespace prefix off an ElementTree tag/attrib key,
    e.g. '{http://www.sap.com/adt/core}name' -> 'name'."""
    return tag.split('}')[-1] if '}' in tag else tag


def _local_attr(elem, *names):
    """First attribute value on `elem` whose local (namespace-stripped) name is in
    `names`. SAP ADT responses inconsistently prefix attributes (adtcore:name vs
    bare name) across endpoints/releases, so callers should not assume either form."""
    for k, v in elem.attrib.items():
        if _local_tag(k) in names:
            return v
    return None


def _elem_text(elem):
    """Concatenated text content of `elem` (handles simple text and mixed content)."""
    return ''.join(elem.itertext()).strip()


def _aunit_alert(al, level, location):
    """One <alert> element as {'kind','severity','title','message','location','level'}.

    `level` is where SAP hung it: 'method', 'class', 'program' or 'run'. `location` is
    the default place; a stack entry with a URI is more exact and replaces it."""
    title = ''
    message_parts = []
    for child in al.iter():
        ctag = _local_tag(child.tag)
        if ctag == 'title' and not title:
            title = _elem_text(child)
        elif ctag == 'detail':
            text = _local_attr(child, 'text') or _elem_text(child)
            if text:
                message_parts.append(text)
        elif ctag == 'stackEntry':
            location = _local_attr(child, 'uri') or location
    return {
        'kind': _local_attr(al, 'kind') or '',
        'severity': _local_attr(al, 'severity') or '',
        'title': title,
        'message': ' | '.join(message_parts) if message_parts else title,
        'location': location,
        'level': level,
    }


def _aunit_warning(result):
    """What passed/failed alone would hide about a run, or None for a plain result.

    A test class above the client's allowed risk level is skipped by SAP, and the run
    still answers 200 with zero tests (measured on NS4, 2026-12-22)."""
    above_method = [a for a in result['alerts'] if a['level'] != 'method']
    executed = result['passed'] + result['failed']
    if executed and not above_method and not result['skipped_classes']:
        return None

    parts = []
    if not executed:
        parts.append("No test was executed: this is NOT a pass.")
    if result['skipped_classes']:
        names = ', '.join(f"{c['name']} (risk level {c['risk_level'] or 'not given'})"
                          for c in result['skipped_classes'])
        parts.append(f"Test classes that ran no method: {names}.")
    if above_method:
        parts.append("SAP reports, outside any test method: "
                     + '; '.join(f"{a['location']}: {a['title']}" for a in above_method) + '.')
    elif not executed:
        parts.append("SAP gave no reason. Possible causes: the object has no test class, the "
                     "name is wrong, or the tests were skipped.")
    if not executed or result['skipped_classes']:
        parts.append("SAP skips a test class whose risk level is above the limit of the client "
                     "(transaction SAUNIT_CLIENT_SETUP; without an entry a customer system "
                     "allows only HARMLESS). Do not relabel a risky test to get past the "
                     "limit: report the test as not run and let the owner of the system decide.")
    return ' '.join(parts)


def _parse_aunit_run_result(xml_text):
    """Parse an ABAP Unit abapunit/testruns result XML (v2) into pass/fail counts
    plus a flat list of alerts.

    Tolerant of the two observed alert shapes: a bare <alert kind="..."> directly
    under <testMethod>, or <testMethod><alerts><alert .../></alerts></testMethod> —
    both are found via a plain tag-name walk, so nesting doesn't matter.

    Alerts on a test class, on the program or on the whole run are returned too, with
    their `level`; `passed`/`failed`/`errors` count test METHODS only. SAP repeats a
    method's runtime abortion on its class; that copy is left out.

    Returns dict: {'passed', 'failed', 'errors', 'duration', 'alerts', 'coverage_uri',
                   'skipped_classes', 'warning', 'unreadable'}
    Never raises. An empty response, or one that is not a run result, sets `unreadable`
    to the reason: its zeros mean "not known", never "no tests".
    """
    result = {'passed': 0, 'failed': 0, 'errors': 0, 'duration': 0.0,
              'alerts': [], 'coverage_uri': None,
              'skipped_classes': [], 'warning': None, 'unreadable': None}
    if not xml_text or not xml_text.strip():
        return {**result, 'unreadable': 'the response is empty'}
    try:
        root = ET.fromstring(xml_text)
    except ET.ParseError as exc:
        return {**result, 'unreadable': f'the response is not valid XML ({exc})'}
    if _local_tag(root.tag) != 'runResult':
        return {**result, 'unreadable': f'the response is <{_local_tag(root.tag)}>, not a run result'}

    # Coverage measurement URI, if this run was started with coverage="true".
    for elem in root.iter():
        if _local_tag(elem.tag) == 'coverage':
            uri = _local_attr(elem, 'uri')
            if uri and '/coverage/measurements/' in uri:
                result['coverage_uri'] = uri
            break

    total_duration = 0.0

    def own_alerts(elem, level, location):
        """Alerts of `elem` itself, not those of a program, class or method below it."""
        found = []
        for child in elem:
            tag = _local_tag(child.tag)
            if tag == 'alert':
                found.append(_aunit_alert(child, level, location))
            elif tag not in ('program', 'testClass', 'testMethod'):
                found.extend(own_alerts(child, level, location))
        return found

    result['alerts'].extend(own_alerts(root, 'run', 'run'))
    for program in root.iter():
        if _local_tag(program.tag) == 'program':
            result['alerts'].extend(
                own_alerts(program, 'program', _local_attr(program, 'name') or 'program'))

    for tc in root.iter():
        if _local_tag(tc.tag) != 'testClass':
            continue
        class_name = _local_attr(tc, 'name') or ''
        methods = [tm for tm in tc.iter() if _local_tag(tm.tag) == 'testMethod']
        if not methods:
            result['skipped_classes'].append(
                {'name': class_name, 'risk_level': _local_attr(tc, 'riskLevel') or ''})

        # SAP's copy keeps the stack, so a class alert from another place is a different
        # finding. Without a stack `location` is only our default and says nothing.
        def alert_key(a, default_location):
            place = '' if a['location'] == default_location else a['location']
            return (a['kind'], a['title'], a['message'], place)

        seen_in_methods = set()
        for tm in methods:
            method_name = _local_attr(tm, 'name') or ''
            exec_time = _local_attr(tm, 'executionTime')
            try:
                total_duration += float(exec_time) if exec_time is not None else 0.0
            except (TypeError, ValueError):
                pass

            location = f"{class_name}->{method_name}" if class_name else method_name
            method_alerts = [_aunit_alert(al, 'method', location)
                             for al in tm.iter() if _local_tag(al.tag) == 'alert']
            if method_alerts:
                result['failed'] += 1
                if any(a['kind'] == 'exception' for a in method_alerts):
                    result['errors'] += 1
                result['alerts'].extend(method_alerts)
                seen_in_methods.update(alert_key(a, location) for a in method_alerts)
            else:
                result['passed'] += 1

        result['alerts'].extend(
            a for a in own_alerts(tc, 'class', class_name)
            if alert_key(a, class_name) not in seen_in_methods)

    result['duration'] = round(total_duration, 3)
    result['warning'] = _aunit_warning(result)
    return result


def _parse_coverage_measurement(xml_text):
    """Parse a coverage-measurement response into the object-level
    statement/branch/procedure aggregate: {'executed','total','percent'} per type.

    Only the root element's OWN direct-child <coverages> is read (the whole-object
    aggregate) — per-method drill-down nodes live deeper under <nodes> and are
    intentionally not surfaced here. Returns None if no valid metric is found;
    never raises on malformed XML/attrs.
    """
    if not xml_text or not xml_text.strip():
        return None
    try:
        root = ET.fromstring(xml_text)
    except ET.ParseError:  # audit: empty-ok None = coverage not measured, reported as such
        return None

    def _own_coverages(elem):
        for child in elem:
            if _local_tag(child.tag) == 'coverages':
                return child
        return None

    coverages_elem = _own_coverages(root)
    if coverages_elem is None:
        # S/4HANA (NS4, 2026-11-16) puts no aggregate on ADT_ROOT_NODE: it sits on the
        # first <nodes>/<node>, the object itself (CLAS/OCI). Reading the root only made
        # every coverage request come back None while SAP had measured 5/5 statements.
        for child in root:
            if _local_tag(child.tag) != 'nodes':
                continue
            for node in child:
                if _local_tag(node.tag) == 'node':
                    coverages_elem = _own_coverages(node)
                    break
            break
    if coverages_elem is None:
        return None

    summary = {}
    for cov in coverages_elem:
        if _local_tag(cov.tag) != 'coverage':
            continue
        ctype = _local_attr(cov, 'type') or ''
        if ctype not in ('statement', 'branch', 'procedure'):
            continue
        try:
            total = float(_local_attr(cov, 'total') or 0)
            executed = float(_local_attr(cov, 'executed') or 0)
        except (TypeError, ValueError):
            continue
        if total < 0 or executed < 0:
            continue
        percent = round((executed / total) * 100, 2) if total else 0.0
        summary[ctype] = {'executed': int(executed), 'total': int(total), 'percent': percent}

    return summary or None


def classify_text_search_error(status_code):
    """Map a textSearch HTTP error status to a clear, actionable reason string.
    Mirrors arc-1's classifyTextSearchError() decision table (401/403/404/500/501)."""
    if status_code in (401, 403):
        return ("User lacks authorization for source code search (check the S_ADT_RES "
                "authorization object), or the endpoint isn't exposed to this user/role.")
    if status_code == 404:
        return ("textSearch is not available on this SAP system/release — the ICF "
                "service /sap/bc/adt/repository/informationsystem/textSearch is not "
                "activated (SICF), or SAP_BASIS is older than 7.51. "
                "Use adt_search (object-name search) instead.")
    if status_code == 500:
        return "Search framework error on the SAP system (component BC-DWB-AIE)."
    if status_code == 501:
        return "Not implemented — source code search requires SAP_BASIS >= 7.51."
    return f"textSearch returned HTTP {status_code}."


def _parse_code_search_results(xml_text):
    """Parse the textSearch response into a list of {'uri','name','type',
    'description','matches':[{'line','snippet'}...]} per matched object.

    Three shapes handled, tried in order (mirrors arc-1's parseSourceSearchResults):
      1. <objectReference>...<textSearchResult line=".." snippet=".."/>...</objectReference>
      2. Atom feed (<entry><id/><title/></entry>)
      3. Generic fallback: bare <match uri=".." name=".." line=".." snippet=".."/>
    Never raises — malformed/empty XML degrades to an empty list.
    """
    results = []
    if not xml_text or not xml_text.strip():
        return results
    try:
        root = ET.fromstring(xml_text)
    except ET.ParseError:
        return results

    refs = [e for e in root.iter() if _local_tag(e.tag) == 'objectReference']
    if refs:
        for ref in refs:
            matches = []
            for m in ref.iter():
                if _local_tag(m.tag) != 'textSearchResult':
                    continue
                line_raw = _local_attr(m, 'line')
                try:
                    line = int(line_raw) if line_raw is not None else 0
                except ValueError:
                    line = 0
                snippet = _local_attr(m, 'snippet')
                if snippet is None:
                    snippet = _elem_text(m)
                matches.append({'line': line, 'snippet': snippet})
            results.append({
                'uri': _local_attr(ref, 'uri') or '',
                'name': _local_attr(ref, 'name') or '',
                'type': _local_attr(ref, 'type') or '',
                'description': _local_attr(ref, 'description') or '',
                'matches': matches,
            })
        return results

    entries = [e for e in root.iter() if _local_tag(e.tag) == 'entry']
    if entries:
        for entry in entries:
            uri = ''
            title = ''
            for child in entry:
                ctag = _local_tag(child.tag)
                if ctag == 'id' and not uri:
                    uri = _elem_text(child)
                elif ctag == 'title':
                    title = _elem_text(child)
            name = title or (unquote(uri.rstrip('/').split('/')[-1]) if uri else '')
            results.append({'uri': uri, 'name': name, 'type': '', 'description': '', 'matches': []})
        return results

    for node in root.iter():
        if _local_tag(node.tag) != 'match':
            continue
        line_raw = _local_attr(node, 'line')
        try:
            line = int(line_raw) if line_raw is not None else 0
        except ValueError:
            line = 0
        snippet = _local_attr(node, 'snippet')
        if snippet is None:
            snippet = _elem_text(node)
        results.append({
            'uri': _local_attr(node, 'uri') or '',
            'name': _local_attr(node, 'name', 'objectName') or '',
            'type': _local_attr(node, 'type') or '',
            'description': '',
            'matches': [{'line': line, 'snippet': snippet}],
        })
    return results



# ---------------------------------------------------------------------------
# Read-only syntax check: ADT check run (2026-10-27).
#
# syntax_check_via_activation posts to /sap/bc/adt/activation with
# preauditRequested=true, and SAP IGNORES the flag: measured on NS4 on 2026-10-27, a clean
# pending inactive version left DWINACTIV and became the active source while the tool
# answered valid:true. A "syntax check" that activates is not one; a code review (the
# abap-code-checker's gate G1) activated whatever was pending on the object.
# The check run below does not touch the activation endpoint, a lock, a transport or the
# source: POST /sap/bc/adt/checkruns?reporters=abapCheckRun.
# The request/response shapes and the rule that every ambiguous answer is "not measured"
# follow Ozgur Yilmaz's axet-template (MIT; see ../THIRD_PARTY_NOTICES.txt); the
# behaviour on NS4 is measured in docs/specs/2026-10-27-axet-template-adoption.
# ---------------------------------------------------------------------------
CHECKRUN_PATH = '/sap/bc/adt/checkruns'
CHECKRUN_REPORTER = 'abapCheckRun'
CHECKRUN_NS = 'http://www.sap.com/adt/checkrun'
CHECKRUN_SCOPE = (
    "ADT check run, syntax only (reporter=abapCheckRun): NOT ATC, NOT ABAP Unit, NOT "
    "co-activation dependencies, NOT authorisations. `version` says what was checked: "
    "'inactive' the pending version, 'active' the running one.")


DUMP_PATH = '/sap/bc/adt/runtime/dump/'
DUMP_DEFAULT_SECTIONS = ('short text', 'what happened', 'error analysis',
                         'how to correct', 'information on where terminated',
                         'source code extract', 'active calls')


USAGE_SNIPPET_BATCH = 10
_USAGE_NS = 'http://www.sap.com/adt/ris/usageReferences'


def _local(tag):
    return tag.split('}')[-1]


def _local_attrs(el):
    return {_local(k): v for k, v in el.attrib.items()}


def parse_usage_references(xml_text):
    """usageReferences result -> one dict per object that uses the target.

    The result is a tree: packages appear as parent nodes with no usageInformation and
    are dropped, because they hold the users rather than use anything. Each entry keeps
    the `object_identifier` SAP needs to return line positions (usage_snippets).
    """
    results = []
    try:
        root = ET.fromstring(xml_text)
    except ET.ParseError:
        return results
    for ref in root.iter():
        if _local(ref.tag) != 'referencedObject':
            continue
        ref_attrs = _local_attrs(ref)
        usage = ref_attrs.get('usageInformation', '')
        adt = next((c for c in ref if _local(c.tag) == 'adtObject'), None)
        if adt is None:
            continue
        a = _local_attrs(adt)
        name, obj_type = a.get('name', ''), a.get('type', '')
        if not name or not obj_type:
            continue
        if obj_type.startswith('DEVC') and not usage:
            continue
        pkg = next((_local_attrs(c).get('name', '') for c in adt
                    if _local(c.tag) == 'packageRef'), '')
        ident = next(((c.text or '').strip() for c in ref
                      if _local(c.tag) == 'objectIdentifier'), '')
        entry = {'name': name, 'type': obj_type, 'uri': ref_attrs.get('uri', ''),
                 'description': a.get('description', ''), 'package': pkg,
                 'usage': [u for u in usage.split(',') if u]}
        if ident:
            entry['object_identifier'] = ident
        results.append(entry)
    return results


def usage_snippet_body(identifiers):
    from xml.sax.saxutils import escape
    ids = ''.join(f'<u:objectIdentifier optional="false">{escape(i)}</u:objectIdentifier>'
                  for i in identifiers)
    return ('<?xml version="1.0" encoding="UTF-8"?>'
            f'<u:usageSnippetRequest xmlns:u="{_USAGE_NS}">'
            f'<u:objectIdentifiers>{ids}</u:objectIdentifiers><u:affectedObjects/>'
            '</u:usageSnippetRequest>')


_POS_RE = re.compile(r'#start=(\d+),(\d+)(?:;end=(\d+),(\d+))?')


def parse_usage_snippets(xml_text):
    """usageSnippets result -> {object_identifier: [{uri, line, column, ..., code}]}.

    Lines are 1-based, columns as SAP gives them. For a method the position can be
    relative to the method include, which the `uri` names.
    """
    out = {}
    try:
        root = ET.fromstring(xml_text)
    except ET.ParseError:
        return out
    for obj in root.iter():
        if _local(obj.tag) != 'codeSnippetObject':
            continue
        ident = next(((c.text or '').strip() for c in obj
                      if _local(c.tag) == 'objectIdentifier'), '')
        positions = []
        for snip in obj.iter():
            if _local(snip.tag) != 'codeSnippet':
                continue
            at = _local_attrs(snip)
            uri = at.get('uri', '')
            pos = {'uri': uri.split('#')[0]}
            m = _POS_RE.search(uri)
            if m:
                pos['line'], pos['column'] = int(m.group(1)), int(m.group(2))
                if m.group(3):
                    pos['end_line'], pos['end_column'] = int(m.group(3)), int(m.group(4))
            content = next((c.text or '' for c in snip if _local(c.tag) == 'content'), '')
            pos['code'] = content.rstrip()
            if at.get('matches'):
                pos['matches'] = at['matches']
            positions.append(pos)
        out.setdefault(ident, []).extend(positions)
    return out


def parse_main_programs(xml_text):
    """includes/<name>/mainprograms -> [{name, type, uri}] (programs or function groups)."""
    out = []
    try:
        root = ET.fromstring(xml_text)
    except ET.ParseError:
        return out
    for el in root.iter():
        if _local(el.tag) == 'objectReference':
            a = _local_attrs(el)
            if a.get('name'):
                out.append({'name': a['name'], 'type': a.get('type', ''), 'uri': a.get('uri', '')})
    return out


def deletion_check_body(object_url):
    from xml.sax.saxutils import quoteattr
    return ('<?xml version="1.0" encoding="UTF-8"?>'
            '<del:checkRequest xmlns:del="http://www.sap.com/adt/deletion" '
            'xmlns:adtcore="http://www.sap.com/adt/core">'
            f'<del:object adtcore:uri={quoteattr(object_url)}/></del:checkRequest>')


def parse_deletion_check(xml_text):
    """deletion/check -> {deletable, strong_references, weak_references, messages,
    locked_in}. None when SAP answered about no object (an unknown URI)."""
    try:
        root = ET.fromstring(xml_text)
    except ET.ParseError:  # audit: empty-ok None = no answer; the caller reports the check as unavailable
        return None
    obj = next((el for el in root.iter() if _local(el.tag) == 'object'), None)
    if obj is None:
        return None
    a = _local_attrs(obj)

    def _int(v):
        try:
            return int(v)
        except (TypeError, ValueError):
            return 0
    messages = []
    for m in obj.iter():
        if _local(m.tag) != 'message':
            continue
        text = next(((c.text or '').strip() for c in m if _local(c.tag) == 'text'), '')
        if text:
            messages.append({'type': _local_attrs(m).get('type', ''), 'text': text})
    trkorr = owner = ''
    for el in obj.iter():
        if _local(el.tag) == 'trkorr' and (el.text or '').strip():
            trkorr = el.text.strip()
        if _local(el.tag) == 'owner' and (el.text or '').strip():
            owner = el.text.strip()
    out = {'name': a.get('name', ''), 'type': a.get('type', ''),
           'deletable': a.get('isDeletable', '').lower() == 'true',
           'strong_references': _int(a.get('externalStrongReferences')),
           'weak_references': _int(a.get('externalWeakReferences')),
           'messages': messages}
    if a.get('packageName'):
        out['package'] = a['packageName']
    if trkorr:
        out['locked_in'] = {'transport': trkorr, 'owner': owner}
    return out


def _activation_outcome(result):
    """(activated, why not) from activate_object's dict: it answers a refusal, it does not raise."""
    if result.get('success'):
        return True, None
    said = [str(e.get('message') or '') if isinstance(e, dict) else str(e)
            for e in result.get('errors') or []]
    return False, '; '.join(s for s in said if s) or 'SAP did not activate it and gave no reason'


def parse_enqueue_owner(text):
    """Owner of an ENQUEUE lock from ADT's refusal (message EU510, V1 = user), or None."""
    if not text or '>EU<' not in text or '>510<' not in text:
        return None
    m = re.search(r'<entry key="T100KEY-V1">([^<]*)</entry>', text)
    return (m.group(1).strip().upper() or 'UNKNOWN') if m else 'UNKNOWN'


_TRANSPORT_RELS = ('http://www.sap.com/adt/relations/transport/request',
                   'http://www.sap.com/adt/relations/transports')
_CTS_ID_RE = re.compile(r'^[A-Z0-9]{3}[A-Z][A-Z0-9]{6}$')


def revision_links(xml_text):
    """hrefs of rel=".../relations/versions" links in an object's metadata, in order."""
    try:
        root = ET.fromstring(xml_text)
    except ET.ParseError:  # audit: empty-ok no link falls back to source/main/versions, whose read raises on failure
        return []
    return [_local_attrs(el).get('href', '') for el in root.iter()
            if _local(el.tag) == 'link'
            and _local_attrs(el).get('rel') == 'http://www.sap.com/adt/relations/versions'
            and _local_attrs(el).get('href')]


def _revision_transport(links):
    """CTS id of a version, from its transport link (rules from ARC-1's revision-feed.js).

    adtcore:name carries the id; an href tail counts only when it looks like a CTS id
    (ADT also emits hrefs ending in reference?obj_name=...); title/version last.
    """
    for a in links:
        if a.get('rel') not in _TRANSPORT_RELS:
            continue
        if (a.get('name') or '').strip():
            return a['name'].strip()
        tail = (a.get('href') or '').split('/')[-1].split('?')[0].strip().upper()
        if _CTS_ID_RE.match(tail):
            return tail
        for k in ('title', 'version'):
            v = (a.get(k) or '').strip().upper()
            if _CTS_ID_RE.match(v):
                return v
    return ''


def parse_revision_feed(xml_text):
    """Atom versions feed -> [{id, author, date, versionTitle, transport, uri}], or None
    when the answer is not a versions feed (so it is never mistaken for 'no history')."""
    try:
        root = ET.fromstring(xml_text)
    except ET.ParseError:  # audit: empty-ok None = not a feed; get_object_revisions raises on it
        return None
    if _local(root.tag) != 'feed':
        return None
    out = []
    for entry in root:
        if _local(entry.tag) != 'entry':
            continue
        def text(tag):
            el = next((c for c in entry if _local(c.tag) == tag), None)
            return (el.text or '').strip() if el is not None else ''
        author = next((c for c in entry if _local(c.tag) == 'author'), None)
        name = ''
        if author is not None:
            name = next(((n.text or '').strip() for n in author if _local(n.tag) == 'name'), '')
        content = next((c for c in entry if _local(c.tag) == 'content'), None)
        src = _local_attrs(content).get('src', '') if content is not None else ''
        if not src:
            return None
        transport = _revision_transport([_local_attrs(c) for c in entry if _local(c.tag) == 'link'])
        rev = {'id': text('id'), 'author': name, 'date': text('updated'), 'uri': src}
        if text('title'):
            rev['versionTitle'] = text('title')
        if transport:
            rev['transport'] = transport
            rev['version'] = transport  # the key this list used to carry
        out.append(rev)
    return out


TEXT_ELEMENT_CT = {
    'symbols': 'application/vnd.sap.adt.textelements.symbols.v1',
    'selections': 'application/vnd.sap.adt.textelements.selections.v1',
    'headings': 'application/vnd.sap.adt.textelements.headings.v1',
}
_TEXT_ELEMENT_COLLECTIONS = {'class': 'classes', 'program': 'programs',
                             'functiongroup': 'functiongroups'}


def text_elements_url(kind, name):
    """/sap/bc/adt/textelements/<collection>/<name> -- the pool, and its lock target."""
    k = (kind or '').lower().replace('_', '')
    k = {'clas': 'class', 'prog': 'program', 'report': 'program', 'fugr': 'functiongroup',
         'functiongroups': 'functiongroup'}.get(k, k)
    if k not in _TEXT_ELEMENT_COLLECTIONS:
        raise ValueError(f"text elements exist for class, program, functiongroup -- not {kind!r}")
    return f"/sap/bc/adt/textelements/{_TEXT_ELEMENT_COLLECTIONS[k]}/{adt_name(name)}"


def parse_lock_result(text):
    """ADT lock answer -> {handle, corrnr, local}."""
    def field(tag):
        m = re.search(rf'<{tag}>([^<]*)</{tag}>', text or '')
        return m.group(1).strip() if m else ''
    return {'handle': field('LOCK_HANDLE'), 'corrnr': field('CORRNR'),
            'local': field('IS_LOCAL').upper() == 'X'}


def parse_text_elements(text):
    """Raw text-pool part -> [{key, text, max_length?, ddic_ref?}].

    '@MaxLength:N' precedes a text symbol. '@DDICReference' precedes a selection
    text that takes the field's dictionary label (TEXTPOOL flag 'D'); it carries no
    '=' and used to be skipped, so a transferred selection screen lost the flag and
    showed the stored text as plain text (DAD -> NR4 pilot, 2026-12-14).
    """
    out, max_len, ddic = [], None, False
    for line in (text or '').splitlines():
        line = line.rstrip('\r')
        if not line.strip():
            continue
        if line.startswith('@MaxLength:'):
            try:
                max_len = int(line.split(':', 1)[1])
            except ValueError:
                max_len = None
            continue
        if line.strip() == '@DDICReference':
            ddic = True
            continue
        key, sep, value = line.partition('=')
        if not sep:
            continue
        entry = {'key': key.strip(), 'text': value}
        if max_len is not None:
            entry['max_length'] = max_len
        if ddic:
            entry['ddic_ref'] = True
        out.append(entry)
        max_len, ddic = None, False
    return out


def render_text_elements(part, entries):
    """[{key, text, max_length?, ddic_ref?}] -> the raw text SAP takes back for that part."""
    lines = []
    for e in entries:
        if part == 'symbols':
            n = e.get('max_length') or max(len(e.get('text', '')), 1)
            lines += [f"@MaxLength:{n}", f"{e['key']}={e.get('text', '')}", '']
        elif part == 'selections' and e.get('ddic_ref'):
            lines += ['@DDICReference', f"{e['key']}={e.get('text', '')}", '']
        else:
            lines.append(f"{e['key']}={e.get('text', '')}")
    return '\n'.join(lines) + ('\n' if lines and lines[-1] != '' else '')


def group_dumps(dumps, now_iso=None, new_hours=24):
    """ST22 list -> one row per (runtime error, program), most frequent first.

    Each row: error, program, title, count, users, first, last, dump (the newest
    one's link) and `new` -- True when the group's FIRST occurrence in this list is
    within `new_hours` of now. "New" is relative to the dumps fetched: a group older
    than the window looks new, so the caller fetches a window wider than new_hours.
    """
    from datetime import datetime, timezone, timedelta

    def ts(v):
        try:
            return datetime.fromisoformat((v or '').replace('Z', '+00:00'))
        except ValueError:
            return None
    now = ts(now_iso) if now_iso else datetime.now(timezone.utc)
    groups = {}
    for d in dumps:
        cats = d.get('categories') or []
        key = (cats[0] if cats else '', cats[1] if len(cats) > 1 else '')
        g = groups.setdefault(key, {'error': key[0], 'program': key[1],
                                    'title': d.get('title', ''), 'count': 0, 'users': set(),
                                    'first': None, 'last': None, 'dump': d.get('dump')})
        g['count'] += 1
        if d.get('user'):
            g['users'].add(d['user'])
        t = ts(d.get('date'))
        if t and (g['first'] is None or t < g['first']):
            g['first'] = t
        if t and (g['last'] is None or t > g['last']):
            g['last'], g['dump'] = t, d.get('dump')
            g['title'] = d.get('title', g['title'])
    out = []
    for g in groups.values():
        g['new'] = bool(g['first'] and now - g['first'] <= timedelta(hours=new_hours))
        g['users'] = sorted(g['users'])
        for k in ('first', 'last'):
            g[k] = g[k].strftime('%Y-%m-%dT%H:%M:%SZ') if g[k] else ''
        out.append(g)
    out.sort(key=lambda g: g['last'], reverse=True)
    out.sort(key=lambda g: -g['count'])
    return out


def parse_formatted_dump(text, sections=None, max_chars=6000):
    """Split ADT's formatted dump text into its header fields and ST22 chapters.

    The text is blocks between dashed lines; a chapter block starts `|<Title>` and its
    lines start `|`. The first block is the header (`Category   ABAP programming error`).
    `sections`: titles (case-insensitive prefixes) to return; default the chapters a
    diagnosis needs. Every chapter's title and size is listed in `available`, so a caller
    can ask for "Chosen variables" or "System environment" by name.
    """
    import re
    blocks, cur = [], []
    for line in (text or '').replace('\r\n', '\n').split('\n'):
        if re.match(r'^-{20,}\s*$', line):
            if cur:
                blocks.append(cur)
            cur = []
        elif line.strip():
            cur.append(line.rstrip())
    if cur:
        blocks.append(cur)

    def clean(ln):
        # chapter lines are framed: '|text ... |'
        ln = ln.rstrip()
        if ln.endswith('|'):
            ln = ln[:-1].rstrip()
        return ln[1:] if ln.startswith('|') else ln

    def is_title(t):
        # A chapter title is words ("Short Text", "What happened?"); the tables inside a
        # chapter (source extract, variables, call stack) bring their own dashed lines,
        # and their first rows ("Line |Code", "18|...", "IV_ROW_COUNT", "No.   Ty.")
        # must stay in the chapter they belong to.
        t = t.strip()
        return (len(t.split()) >= 2 and any(c.islower() for c in t) and '|' not in t
                and not t[:1].isdigit() and not re.search(r'\s{3,}', t))

    header, chapters = {}, []
    for block in blocks:
        if block[0].startswith('|'):
            lines = [clean(ln) for ln in block]
            title = lines[0].strip()
            if is_title(title):
                body, start = [], 1
            elif chapters:
                title, body = chapters.pop()
                body, start = ([body, ''] if body else []), 0
            else:
                continue
            raw = lines[start:]
            ind = min((len(b) - len(b.lstrip()) for b in raw if b.strip()), default=0)
            body += [b[ind:] if b.strip() else '' for b in raw]
            chapters.append((title, '\n'.join(body).strip()))
        elif not chapters:
            for ln in block:
                m = re.match(r'^(\S.*?)\s{2,}(\S.*)$', ln)
                if m:
                    header[m.group(1).strip()] = m.group(2).strip()

    wanted = [s.strip().lower() for s in (sections or DUMP_DEFAULT_SECTIONS) if s.strip()]
    picked, truncated = {}, []
    for title, body in chapters:
        if any(title.lower().startswith(w) for w in wanted):
            if len(body) > max_chars:
                truncated.append(title)
                body = body[:max_chars] + '\n... (truncated; ask for this section with a larger max_chars)'
            picked[title] = body
    return {'header': header, 'sections': picked,
            'available': [{'title': t, 'chars': len(b)} for t, b in chapters],
            'truncated': truncated}


def checkrun_body(object_uri, version='inactive', content=None, context=None):
    """The check-run request body. `object_uri` is the object's root URI.

    `context` is the URI of the program an include is compiled in. Without it SAP does not
    check an include at all ("Select a master program for include ... in the properties
    view", status notProcessed -- NS4, 2026-12-12, a Z include and a /ITETR/ one alike);
    Eclipse sends it as `?context=<encoded main program URI>` on the object's URI.

    With `content`, SAP compiles that source AS IF it were stored at the URI, without
    writing it: an artifact with the base64 source under `<chkrun:artifacts>` (the body
    Eclipse ADT sends; ported from ARC-1 1.10.1 `adt/devtools.js`, MIT). That is the check
    BEFORE a push, which a failed push used to be the only way to get.
    """
    uri = (object_uri or '').split('?')[0]
    if uri.endswith('/source/main'):
        uri = uri[:-len('/source/main')]
    target = uri + ('?context=' + quote(context, safe='') if context else '')
    esc = lambda v: (str(v).replace('&', '&amp;').replace('<', '&lt;')  # noqa: E731
                     .replace('>', '&gt;').replace('"', '&quot;'))
    if content is not None:
        encoded = base64.b64encode(content.encode('utf-8')).decode('ascii')
        return ('<?xml version="1.0" encoding="UTF-8"?>'
                '<chkrun:checkObjectList xmlns:chkrun="%s" xmlns:adtcore="http://www.sap.com/adt/core">'
                '<chkrun:checkObject adtcore:uri="%s" chkrun:version="%s"><chkrun:artifacts>'
                '<chkrun:artifact chkrun:contentType="text/plain; charset=utf-8" chkrun:uri="%s/source/main">'
                '<chkrun:content>%s</chkrun:content></chkrun:artifact></chkrun:artifacts>'
                '</chkrun:checkObject></chkrun:checkObjectList>'
                % (CHECKRUN_NS, esc(target), esc(version), esc(uri), encoded))
    return ('<?xml version="1.0" encoding="UTF-8"?>'
            '<chkrun:checkObjectList xmlns:chkrun="%s" xmlns:adtcore="http://www.sap.com/adt/core">'
            '<chkrun:checkObject adtcore:uri="%s" chkrun:version="%s"/></chkrun:checkObjectList>'
            % (CHECKRUN_NS, esc(target), esc(version)))


def _checkrun_position(uri):
    """`...#start=21,25` -> (21, 25); (None, None) when absent."""
    m = re.search(r'#start=(\d+),(\d+)', uri or '')
    return (int(m.group(1)), int(m.group(2))) if m else (None, None)


def parse_checkrun(body, expected_uri=None, version='inactive'):
    """A check-run answer -> ONE verdict dict. No network, never raises.

    verdict: 'clean' | 'errors' | 'not_measured'. Every ambiguous case (empty or broken body,
    no report, another reporter, the object not reported, status other than 'processed', an
    unknown message type) is 'not_measured' -- never 'clean'.
    """
    out = {'verdict': 'not_measured', 'reason': '', 'errors': [], 'warnings': [],
           'status': None, 'status_text': None,
           'scope': {'version': version, 'reporter': CHECKRUN_REPORTER, 'checked': CHECKRUN_SCOPE}}
    if not body or not str(body).strip():
        out['reason'] = 'empty_body'
        return out
    try:
        root = ET.fromstring(str(body))
    except Exception as exc:  # noqa: BLE001
        out['reason'] = 'broken_xml:%s' % type(exc).__name__
        return out
    ns = '{%s}' % CHECKRUN_NS
    reports = list(root.iter(ns + 'checkReport'))
    if not reports:
        out['reason'] = 'no_report'
        return out
    ours = [r for r in reports if r.get(ns + 'reporter') == CHECKRUN_REPORTER]
    if not ours:
        out['reason'] = 'other_reporter:%s' % ','.join(
            sorted({r.get(ns + 'reporter') or '?' for r in reports}))
        return out
    if expected_uri:
        # SAP echoes the URI it was sent, `?context=...` included for an include.
        def _bare(u):
            return unquote((u or '').split('?')[0].replace('/source/main', '').rstrip('/')).lower()
        target = _bare(expected_uri)
        ours = [r for r in ours if _bare(r.get(ns + 'triggeringUri')) == target]
        if not ours:
            out['reason'] = 'object_not_reported'
            return out
    for r in ours:
        status = r.get(ns + 'status')
        out['status'], out['status_text'] = status, r.get(ns + 'statusText')
        if status != 'processed':
            out['reason'] = 'status=%s: %s' % (status, r.get(ns + 'statusText') or '')
            return out
        for m in r.iter(ns + 'checkMessage'):
            kind = (m.get(ns + 'type') or '').upper()
            line, col = _checkrun_position(m.get(ns + 'uri'))
            t100 = m.find(ns + 't100Key')
            record = {'type': kind, 'message': m.get(ns + 'shortText') or '', 'line': line,
                      'column': col, 'href': m.get(ns + 'uri') or '',
                      't100': ('%s/%s' % (t100.get(ns + 'msgid'), t100.get(ns + 'msgno'))
                               if t100 is not None else None)}
            if kind not in ('E', 'W', 'I'):
                out['reason'] = 'unknown_message_type:%s' % (kind or '<empty>')
                out['errors'], out['warnings'] = [], []
                return out
            (out['errors'] if kind == 'E' else out['warnings']).append(record)
    out['verdict'] = 'errors' if out['errors'] else 'clean'
    out['reason'] = 'processed'
    return out


class SAPADTClient:
    """SAP ADT API Client with support for On-Premise and BTP Cloud authentication"""

    def __init__(self, url=None, user=None, password=None, client=None, language=None,
                 auth_provider=None, auth_type=None):
        """
        Initialize SAP ADT Client

        Args:
            url: SAP system URL
            user: Username (for basic auth)
            password: Password (for basic auth)
            client: SAP client number
            language: Language code
            auth_provider: Optional IAuthProvider instance for custom auth
            auth_type: Optional auth type hint ('basic', 'jwt', 'service_key')
        """
        # Validate configuration if using defaults from .conn_adt
        if not any([url, user, password, client, auth_provider]):
            is_valid, error_msg = validate_sap_config()
            if not is_valid:
                raise SAPConnectionError(error_msg)

        self.url = url or ADT_SAP_URL
        self.user = user or ADT_SAP_USER
        self.password = password or ADT_SAP_PASSWORD
        self.client = client or ADT_SAP_CLIENT
        self.language = language or ADT_SAP_LANGUAGE
        self.csrf_token = None
        self.cookies = None

        # Debug logging - initialize before auth provider (used in error handling)
        self.debug_enabled = (os.getenv('ADT_SAP_DEBUG') == '1') or (os.getenv('SAP_ADT_DEBUG') == '1')
        self.debug_log_path = None
        if self.debug_enabled:
            explicit_dir = get_explicit_working_dir()
            log_dir = explicit_dir if explicit_dir else Path.cwd()
            self.debug_log_path = log_dir / "sap_adt_debug.log"
            try:
                self.debug_log_path.parent.mkdir(parents=True, exist_ok=True)
            except Exception:
                pass  # Fail silently if debug log can't be created

        # Initialize auth provider
        self._auth_provider = auth_provider or self._create_auth_provider(auth_type)

        # Connection pooling via requests.Session
        from requests.adapters import HTTPAdapter
        from urllib3.util.retry import Retry as _Retry
        self.session = requests.Session()
        self.session.hooks['response'].append(self._refuse_html_source)
        ssl_verify = os.getenv('ADT_SAP_SSL_VERIFY', 'false').lower()
        self.session.verify = ssl_verify in ('true', '1', 'yes')

        _adapter = HTTPAdapter(
            pool_connections=4,
            pool_maxsize=10,
            max_retries=_NoResendAfterTimeout(
                total=3,
                backoff_factor=0.3,
                # NOTE: 500 is deliberately NOT retried. An ADT HTTP 500 is almost
                # always a meaningful application error (ETag mismatch, syntax-at-save,
                # or a CTS object-lock "locked in request" failure) carried in the
                # response body. Retrying it 3x then raising urllib3 RetryError
                # DISCARDS that body and surfaces a useless "too many 500 error
                # responses" — which masked a LIMU CPUB transport-lock for hours.
                # Only retry the genuinely transient statuses.
                status_forcelist=(429, 502, 503, 504),
                allowed_methods=('GET', 'HEAD', 'PUT', 'POST', 'DELETE'),
            ),
        )
        self.session.mount('https://', _adapter)
        self.session.mount('http://', _adapter)
        self.session.headers.update({'Accept-Encoding': 'gzip, deflate'})

        # Set initial headers with auth from provider
        auth_headers = self._get_auth_headers()
        self.session.headers.update(auth_headers)
        is_saml_init = self._auth_provider and getattr(self._auth_provider, 'auth_type', '') == 'saml'
        if not is_saml_init:
            self.session.headers.update({
                'sap-client': self.client,
                'x-sap-adt-sessiontype': 'stateful',
            })
        else:
            self.session.headers.update({'x-sap-adt-sessiontype': 'stateful'})

        # Apply SAML cookies if using SAML auth provider
        if self._auth_provider and self._auth_provider.auth_type == 'saml':
            self._apply_saml_cookies()

        self._csrf_healing = False
        self._install_csrf_recovery()

        # Configurable timeouts (seconds) - override via environment variables
        self.timeout_short = int(os.getenv('ADT_TIMEOUT_SHORT', '30'))
        self.timeout_default = int(os.getenv('ADT_TIMEOUT_DEFAULT', '60'))
        self.timeout_long = int(os.getenv('ADT_TIMEOUT_LONG', '120'))
        # An ATC run is answered when the checks are done: minutes for a package.
        self.timeout_atc = int(os.getenv('ADT_TIMEOUT_ATC', '600'))

        # Retry configuration
        self.max_retries = 3
        self.retry_delay = 1.0  # Initial delay in seconds
        self.retry_on_timeout = True
        self.retry_on_csrf_fail = True
        self.retry_on_lock_conflict = False  # Lock conflicts need manual intervention

        # Last lock CORRNR returned by SAP in the lock response XML.
        # SAP's CORRNR in the lock response is authoritative — it may differ from
        # the corrNr we sent on the LOCK request if stale E071 entries exist.
        self._last_lock_corrnr = None

        # IS_LINK_UP flag from lock response: 'X' means SAP already linked the object
        # to an S-type task under the workbench request. In that case CORRNR holds the
        # S-type task number, not the K-type workbench request — not a conflict.
        self._last_lock_is_link_up = None

        # Effective transport to use for the PUT after a successful lock.
        # Normally equals the user-requested transport, but when IS_LINK_UP=X the
        # S-type task number (CORRNR) should be passed to set_object_source().
        self._last_lock_effective_transport = None

    def _detect_system_type(self) -> str:
        """Detect if this is a SAP BTP Cloud or On-Premise system"""
        if not self.url:
            return 'onprem'

        url_lower = self.url.lower()

        # BTP Cloud indicators
        btp_indicators = [
            '.hana.ondemand.com',
            '.abap.eu10.hana.ondemand.com',
            '.abap.us10.hana.ondemand.com',
            '.abap.ap10.hana.ondemand.com',
            '.abap.jp10.hana.ondemand.com',
            '.authentication.',
            '.cloud.sap',           # S/4HANA Cloud
            '.s4hana.cloud.sap',    # S/4HANA Cloud specific
        ]

        for indicator in btp_indicators:
            if indicator in url_lower:
                return 'cloud'

        return 'onprem'

    def _create_auth_provider(self, auth_type_hint=None) -> Optional[IAuthProvider]:
        """
        Create the appropriate auth provider based on configuration

        Args:
            auth_type_hint: Optional hint for auth type ('basic', 'jwt', 'service_key', 'saml')

        Returns:
            IAuthProvider instance or None (falls back to basic auth)
        """
        if not AUTH_PROVIDERS_AVAILABLE:
            return None

        # Explicit auth type from environment
        env_auth_type = os.getenv('ADT_BTP_AUTH_TYPE', '').lower()

        # Service key path from environment
        service_key_path = os.getenv('ADT_BTP_SERVICE_KEY_PATH')

        # SAML cookies file path for session persistence
        saml_cookies_file = os.getenv('ADT_SAML_COOKIES_FILE')

        # OAuth2/IAS config (headless token auth for BTP Cloud)
        ias_token_url = os.getenv('ADT_IAS_TOKEN_URL', '')
        ias_client_id = os.getenv('ADT_IAS_CLIENT_ID', '')
        ias_client_secret = os.getenv('ADT_IAS_CLIENT_SECRET', '')
        has_ias_config = bool(ias_token_url and ias_client_id and ias_client_secret)

        # Determine auth type — priority: hint > explicit env > config presence > auto-detect
        if auth_type_hint:
            auth_type = auth_type_hint.lower()
        elif env_auth_type:
            auth_type = env_auth_type
        elif service_key_path:
            auth_type = 'service_key'
        elif saml_cookies_file:
            auth_type = 'saml'
        elif has_ias_config:
            auth_type = 'jwt'
        elif self._detect_system_type() == 'cloud':
            if detect_saml_system(self.url):
                auth_type = 'saml'
            else:
                auth_type = 'basic'
        else:
            auth_type = 'basic'

        try:
            if auth_type == 'service_key' and service_key_path:
                service_key_path_obj = Path(service_key_path)
                if not service_key_path_obj.is_absolute():
                    base_dir = conn_path.parent if conn_path else Path.cwd()
                    service_key_path_obj = base_dir / service_key_path
                if service_key_path_obj.exists():
                    return ServiceKeyAuthProvider(service_key_path=str(service_key_path_obj))
                if self.debug_enabled:
                    self._debug(f"[DEBUG] Service key file not found: {service_key_path_obj}, using basic auth")

            elif auth_type == 'jwt':
                # OAuth2 client credentials via IAS (headless, no browser needed)
                # Requires in .conn_adt:
                #   ADT_IAS_TOKEN_URL=https://<tenant>.accounts.ondemand.com/oauth2/token
                #   ADT_IAS_CLIENT_ID=<client_id>
                #   ADT_IAS_CLIENT_SECRET=<client_secret>
                if has_ias_config:
                    return JWTAuthProvider(
                        token_url=ias_token_url,
                        client_id=ias_client_id,
                        client_secret=ias_client_secret,
                    )
                if self.debug_enabled:
                    self._debug('[DEBUG] jwt auth requested but ADT_IAS_TOKEN_URL/CLIENT_ID/CLIENT_SECRET not set')

            elif auth_type == 'saml' and self.url:
                cookies_file = saml_cookies_file
                if not cookies_file:
                    explicit_dir = get_explicit_working_dir()
                    base_dir = explicit_dir if explicit_dir else Path.cwd()
                    cookies_file = base_dir / f".saml_cookies_{self.url.replace('https://', '').replace('http://', '').replace('/', '_')}.json"
                else:
                    cf_path = Path(cookies_file)
                    if not cf_path.is_absolute():
                        explicit_dir = get_explicit_working_dir()
                        base_dir = explicit_dir if explicit_dir else (conn_path.parent if conn_path and conn_path.exists() else Path.cwd())
                        cookies_file = str((base_dir / cf_path).resolve())
                return SAMLAuthProvider(
                    base_url=self.url,
                    username=self.user,
                    password=self.password,
                    cookies_file=str(cookies_file)
                )

            # Default to Basic Auth
            return BasicAuthProvider(
                username=self.user,
                password=self.password
            )

        except Exception as e:
            # If auth provider creation fails, log and fall back to None
            if self.debug_enabled:
                self._debug(f"[DEBUG] Auth provider creation failed: {e}, using basic auth")
            return None

    def _get_auth_headers(self) -> Dict[str, str]:
        """
        Get authentication headers from the auth provider

        Returns:
            Dict with Authorization header (and other auth-related headers)
            For SAML, returns empty dict (cookies handle auth)
        """
        if self._auth_provider:
            # Refresh credentials if needed (for JWT tokens)
            try:
                if not self._auth_provider.is_valid():
                    self._auth_provider.refresh_credentials()
                headers = self._auth_provider.get_auth_headers()
                # For SAML, don't add fallback auth - cookies handle it
                if self._auth_provider.auth_type == 'saml':
                    return {}
                return headers
            except Exception as e:
                if self.debug_enabled:
                    self._debug(f"[DEBUG] Auth provider error: {e}, falling back to basic auth")

        # Fallback to basic auth
        # NTT Studio uyarlamasi: eskiden burada `.encode('ascii')` vardi ve
        # ASCII disi bir sifre bagimsiz olarak UnicodeEncodeError ile
        # patliyordu. Kodlama credential_charset.py'de, varsayilani UTF-8.
        base64_auth = encode_basic_credentials(self.user, self.password)
        return {'Authorization': f'Basic {base64_auth}'}

    def _get_auth_header(self):
        """Generate Basic Authentication header (legacy, for backward compatibility)"""
        headers = self._get_auth_headers()
        return headers.get('Authorization', '')

    def _debug(self, message: str) -> None:
        """Write debug message to log file if debug mode is enabled."""
        if not hasattr(self, 'debug_enabled') or not self.debug_enabled:
            return
        if not hasattr(self, 'debug_log_path') or not self.debug_log_path:
            return
        try:
            with open(self.debug_log_path, "a", encoding="utf-8") as log_file:
                log_file.write(f"{message}\n")
        except Exception:
            pass  # Fail silently

    def _get_cookie_safe(self, name: str, default: str = '') -> str:
        """Safely get a cookie value without crashing on duplicates.

        After multiple stateful session calls, requests.cookiejar accumulates
        multiple entries for cookies like 'sap-contextid' with different path values.
        Calling .get(name) raises CookieConflictError. This method iterates
        and returns the first match.

        Args:
            name: Cookie name to retrieve
            default: Value to return if cookie not found

        Returns:
            Cookie value or default
        """
        for cookie in self.session.cookies:
            if cookie.name == name:
                return cookie.value
        return default

    def _set_cookie_dedup(self, name: str, value: str, domain: str = '', path: str = '/'):
        """Set a cookie with deduplication - removes existing entries first.

        Prevents CookieConflictError by clearing all existing entries with
        the given name before setting the new one.

        Args:
            name: Cookie name
            value: Cookie value
            domain: Cookie domain
            path: Cookie path (default: /)
        """
        # Clear all existing entries with this name
        # Note: cookiejar.clear() only accepts domain/path as kwargs, not name
        to_remove = [c for c in self.session.cookies
                     if c.name == name and (not domain or c.domain == domain) and c.path == path]
        for c in to_remove:
            self.session.cookies.clear(c.domain, c.path)
        # Set the new cookie
        self.session.cookies.set(name, value, domain=domain, path=path)

    def _update_cookies(self, response):
        """Merge response cookies into session to maintain SAP stateful session.

        Bug Fix: sap-contextid cookies accumulate with different path values,
        causing CookieConflictError. Use deduplication for known problematic cookies.
        """
        if response is None or not hasattr(response, 'cookies') or not response.cookies:
            return

        # Cookies that require deduplication (accumulate with different paths)
        dedup_cookies = {'sap-contextid'}

        for cookie in response.cookies:
            if cookie.name in dedup_cookies:
                # Use dedup to prevent CookieConflictError
                self._set_cookie_dedup(
                    cookie.name,
                    cookie.value,
                    domain=cookie.domain or '',
                    path=cookie.path or '/'
                )
            else:
                # Normal update for other cookies
                self.session.cookies.set(cookie.name, cookie.value,
                                         domain=cookie.domain or '',
                                         path=cookie.path or '/')

        # Keep self.cookies in sync for backward compatibility
        if self.cookies is None:
            self.cookies = response.cookies
        else:
            self.cookies.update(response.cookies)

    def _apply_saml_cookies(self):
        """Apply SAML session cookies from the auth provider to the requests session."""
        if not self._auth_provider or self._auth_provider.auth_type != 'saml':
            return

        if not self._auth_provider.is_valid():
            if self.debug_enabled:
                self._debug("[DEBUG] No valid SAML session cookies available")
            return

        # Apply cookies from the SAML provider to the session
        for cookie_dict in self._auth_provider.session_cookies:
            self.session.cookies.set(
                name=cookie_dict['name'],
                value=cookie_dict['value'],
                domain=cookie_dict.get('domain', ''),
                path=cookie_dict.get('path', '/'),
                secure=cookie_dict.get('secure', True)
            )

        if self.debug_enabled:
            session_id = self._auth_provider.get_sap_session_id()
            if session_id:
                self._debug(f"[DEBUG] Applied SAML session cookies: SAP_SESSIONID=...{session_id[-20:]}")

    def _reload_saml_cookies_if_changed(self) -> bool:
        """A new sign-in (login_saml_sso.py rewrote the cookies file) reaches the running server.

        Until 2026-11-24 the server read the file once, at start: after the cookies expired,
        logon still passed on a public /discovery while every read landed on the SAML login
        page, and restarting the server read the same expired file again. Now the next
        request after a new sign-in carries the new cookies; the old session's cookies are
        dropped so SAP does not see two sessions mixed. Never raises: a failure keeps the
        cookies there are and the request reports what SAP answers.
        """
        prov = self._auth_provider
        if not prov or getattr(prov, 'auth_type', '') != 'saml' or not hasattr(prov, 'reload_if_changed'):
            return False
        try:
            if not prov.reload_if_changed():
                return False
            self.session.cookies.clear()
            self._apply_saml_cookies()
            if self.debug_enabled:
                self._debug("[DEBUG] SAML cookies file changed: new sign-in applied")
            return True
        except Exception:  # audit: empty-ok a reload must never break the request it precedes
            return False

    def set_saml_cookies(self, cookies: Dict[str, str]) -> None:
        """
        Set SAML session cookies from external source (e.g., browser automation).

        Args:
            cookies: Dict of cookie name -> value
        """
        if self._auth_provider and self._auth_provider.auth_type == 'saml':
            self._auth_provider.set_cookies(cookies)
            self._apply_saml_cookies()
        else:
            if self.debug_enabled:
                self._debug("[DEBUG] Cannot set SAML cookies: auth provider is not SAML type")

    def is_saml_session_valid(self) -> bool:
        """
        Check if SAML session is valid and has cookies.

        Returns:
            True if SAML session has valid cookies
        """
        return (
            self._auth_provider and
            self._auth_provider.auth_type == 'saml' and
            self._auth_provider.is_valid()
        )

    def _get_headers(self, accept_type="application/vnd.sap.adt.core.v1+xml", content_type=None):
        """Generate standard SAP ADT headers.

        For SAML sessions (BTP Cloud Public Edition), sap-client is intentionally
        omitted: the client is embedded in the session cookie (sap-usercontext) and
        the BTP reverse proxy ignores the sap-client URL/header parameter anyway.

        sap-language mirrors sap-client: ICF honors it as a logon-language override
        so newly created repository objects get adtcore:masterLanguage = this value
        instead of falling back to the connecting user's SU01 default logon language
        (USR01-LANGU). Without it, .conn_adt's ADT_SAP_LANGUAGE was written into the
        create-object XML body but silently ignored by SAP — the session (and thus
        every object created in it) still inherited the user's SU01 language.
        """
        is_saml = self._auth_provider and getattr(self._auth_provider, 'auth_type', '') == 'saml'
        headers = {
            'Authorization': self._get_auth_header(),
            'Accept': accept_type,
            'x-sap-adt-sessiontype': 'stateful'
        }
        if not is_saml:
            headers['sap-client'] = self.client
            if self.language:
                headers['sap-language'] = self.language

        if content_type:
            headers['Content-Type'] = content_type

        if self.csrf_token:
            headers['X-CSRF-Token'] = self.csrf_token

        return headers

    def _should_retry(self, response, attempt, operation=''):
        """Determine if a request should be retried based on response

        Args:
            response: requests.Response object
            attempt: Current attempt number
            operation: Description of operation for logging

        Returns:
            tuple: (should_retry: bool, reason: str)
        """
        if attempt >= self.max_retries - 1:
            return False, "Max retries exceeded"

        status = response.status_code

        # Timeout errors - retry
        if status == 408 or status == 504:
            if self.retry_on_timeout:
                return True, f"Timeout (attempt {attempt + 1})"

        # CSRF token validation failed - retry with fresh token
        if 'CSRF token validation failed' in response.text:
            if self.retry_on_csrf_fail:
                return True, f"CSRF token expired (attempt {attempt + 1})"

        # SAP answered: its reason is in the body, and a create sent again after it (three
        # times, until 2026-12-22) ended as "Unknown error" with that reason thrown away.
        if status >= 500:
            return False, f"Server error {status}"

        # Lock conflicts - don't retry (requires manual intervention)
        if 'is locked by' in response.text.lower() or 'lock' in response.text.lower():
            return False, "Object locked - manual intervention required"

        # Network/connection errors
        if hasattr(response, 'connection_error'):
            if self.retry_on_timeout:
                return True, f"Connection error (attempt {attempt + 1})"

        return False, None

    def _retry_request(self, request_func, operation='API request'):
        """Execute a request with retry logic for transient failures

        Args:
            request_func: Callable that performs the request
            operation: Description for logging

        Returns:
            requests.Response object

        Raises:
            SAPConnectionError: If connection fails after retries
            SAPADTError: If API returns non-retryable error
        """
    

        last_error = None

        for attempt in range(self.max_retries):
            try:
                response = request_func()

                # Check if we should retry
                should_retry, reason = self._should_retry(response, attempt, operation)

                if should_retry:
                    # Calculate exponential backoff delay
                    delay = self.retry_delay * (2 ** attempt)
                    print(f"  [RETRY] {operation} - {reason}, retrying in {delay}s...")
                    time.sleep(delay)

                    # For CSRF failures, force-fetch a FRESH token (skip cache).
                    # A cached token within TTL can be stale server-side — this is
                    # exactly the 403 we just saw, so trusting the cache again
                    # would loop forever.
                    if 'CSRF' in reason:
                        self.fetch_csrf_token(force_refresh=True)

                    continue

                # Success or non-retryable error
                return response

            except requests.exceptions.ReadTimeout as e:
                # SAP has the request and may still be working on it: a create sent again
                # ran up to three times (2026-12-23). A connect timeout is retried below.
                lost = SAPConnectionError(
                    f"{operation}: SAP received the request but did not answer in time ({e}). It may "
                    "have done it: check whether the object exists before sending it again.",
                    url=self.url
                )
                lost.maybe_done = True
                raise lost from e

            except requests.exceptions.Timeout as e:
                last_error = e
                if attempt < self.max_retries - 1 and self.retry_on_timeout:
                    delay = self.retry_delay * (2 ** attempt)
                    print(f"  [RETRY] {operation} - Timeout (attempt {attempt + 1}), retrying in {delay}s...")
                    time.sleep(delay)
                    continue
                else:
                    raise SAPConnectionError(
                        f"Connection timeout after {attempt + 1} attempts: {str(e)}",
                        url=self.url
                    )

            except requests.exceptions.ConnectionError as e:
                last_error = e
                if attempt < self.max_retries - 1 and self.retry_on_timeout:
                    delay = self.retry_delay * (2 ** attempt)
                    print(f"  [RETRY] {operation} - Connection error (attempt {attempt + 1}), retrying in {delay}s...")
                    time.sleep(delay)
                    continue
                else:
                    raise SAPConnectionError(
                        f"Connection failed after {attempt + 1} attempts: {str(e)}",
                        url=self.url
                    )

        # Should not reach here, but just in case
        raise SAPConnectionError(
            f"Request failed after {self.max_retries} retries: {str(last_error) if last_error else 'Unknown error'}",
            url=self.url
        )

    def _csrf_cache_path(self) -> Optional[Path]:
        """Return path to on-disk CSRF token cache, or None if not determinable."""
        try:
            explicit_dir = get_explicit_working_dir()
            base_dir = explicit_dir if explicit_dir else conn_path.parent if conn_path and conn_path.exists() else None
            if base_dir:
                return Path(base_dir) / '.csrf_token.json'
        except Exception:
            pass
        return None

    def _install_csrf_recovery(self) -> None:
        """Retry ANY mutating request once on 403 'CSRF token validation failed'.

        Sixteen of the engine's thirty-three mutating calls carried their own
        inline retry and seventeen did not, so whether a stale token surfaced
        as "forbidden" depended on which tool the consultant happened to reach
        for. `unlock_object` was one of the seventeen, and that one is why a
        restart did not always help: its 403 left the object LOCKED on SAP, and
        an ENQUEUE lock outlives the process that took it.

        Wrapping the session covers all thirty-three and every call added later.
        A call site cannot forget what it does not have to remember -- which is
        the whole reason this lives here rather than in seventeen more places.

        GETs are untouched (they need no token), and the refresh itself is a GET
        so it cannot recurse. `_csrf_healing` guards against re-entry anyway.
        """
        inner = self.session.request

        def request(method, url, **kw):
            self._reload_saml_cookies_if_changed()
            response = inner(method, url, **kw)
            if response.status_code == 400 and _SESSION_LOST.search(response.text or ''):
                return self._after_lost_session(inner, method, url, kw, response)
            if (response.status_code != 403
                    or str(method).upper() not in ('POST', 'PUT', 'DELETE')
                    or self._csrf_healing
                    or 'CSRF' not in (response.text or '')):
                return response
            self._csrf_healing = True
            try:
                self.fetch_csrf_token(force_refresh=True)
            except Exception:
                # Cannot refresh -- hand back the original 403 rather than a
                # connection error, so the caller reports what SAP actually said.
                return response
            finally:
                self._csrf_healing = False
            headers = dict(kw.pop('headers', None) or {})
            headers['X-CSRF-Token'] = self.csrf_token
            if self.debug_enabled:
                self._debug(f"[DEBUG] CSRF 403 on {str(method).upper()} {url} — "
                            f"refreshed and retried once")
            return inner(method, url, headers=headers, **kw)

        self.session.request = request

    def _session_cookie_withheld(self) -> bool:
        """True when SAP marked its session cookie Secure and our address is http://.

        Such a cookie is never sent over http, so SAP gets the context id without the
        session it belongs to and refuses every call after the first."""
        return (self.url or '').lower().startswith('http://') and any(
            c.secure and c.name.lower().startswith('sap_sessionid') for c in self.session.cookies)

    def _after_lost_session(self, inner, method, url, kw, response):
        """Forget a session SAP no longer has; repeat a read once on a new one, else raise.

        2026-12-22, a consultant's project: every call after the first answered "400 Session
        not found" and logon said "Failed to obtain CSRF token", with a hint to check the VPN.
        The dead cookies stayed in the jar, so only a restart helped. A write is not repeated:
        its lock was in the lost session, and the object may have changed since it was read."""
        withheld = self._session_cookie_withheld()
        restored = self._session_is_restored()
        for c in list(self.session.cookies):
            n = c.name.lower()
            # Behind SAML the session cookie IS the sign-in; only the context is dropped.
            if n == 'sap-contextid' or (n.startswith('sap_sessionid') and not restored):
                self.session.cookies.clear(c.domain, c.path, c.name)
        said = dict(url=url, status_code=response.status_code,
                    response_text=(response.text or '')[:4000])
        if withheld:
            raise SAPSessionLostError(
                f"SAP does not find the session: it allows its session cookie only over https, "
                f"and ADT_SAP_URL is {self.url}. Put the system's https address and port in "
                f"ADT_SAP_URL (.conn_adt), then restart the ADT server.", **said)
        if str(method).upper() == 'GET':
            again = inner(method, url, **kw)
            if again.status_code != 400 or not _SESSION_LOST.search(again.text or ''):
                return again
            raise SAPSessionLostError(
                "SAP does not find the session, also not a new one. If the address leads to "
                "several application servers, use the address of one of them in ADT_SAP_URL.",
                **said)
        raise SAPSessionLostError(
            "SAP ended the session, so this change was not made and its locks are gone. The next "
            "call opens a new session: read the object again, then repeat the change.", **said)

    def _session_is_restored(self) -> bool:
        """True when this process starts with the SAME SAP session it had before.

        A CSRF token is bound to the SAP session that issued it. Caching the
        token across processes is therefore only sound when the SESSION comes
        back too. SAML does that: the cookies are persisted next to the project
        and reapplied in __init__ (`_apply_saml_cookies`). Basic auth does not
        -- every process opens a brand new session, so a token read back off
        disk belongs to a session SAP has already forgotten, and every write
        answers 403 "CSRF token validation failed".

        That is the shape consultants reported as "the kit says forbidden":
        restarting aXet made a THIRD session and loaded the same dead token, so
        the restart appeared not to help, and it kept not helping until the 6h
        TTL ran out. Measured on NS4 2026-09-03: token from session A + a fresh
        cookie jar -> 403; the same request after force_refresh -> 200.
        """
        return bool(self._auth_provider
                    and getattr(self._auth_provider, 'auth_type', '') == 'saml')

    def _load_csrf_from_cache(self) -> Optional[str]:
        """Load CSRF token from disk cache if still fresh (< 6h)."""
        if not self._session_is_restored():
            return None
        cache_path = self._csrf_cache_path()
        if not cache_path or not cache_path.exists():
            return None
        try:
            data = json.loads(cache_path.read_text())
            age = time.time() - float(data.get('fetched_at', 0))
            if age < 21600:
                return data.get('token')
        except Exception:
            pass
        return None

    def _save_csrf_to_cache(self, token: str) -> None:
        """Persist CSRF token to disk cache with timestamp."""
        cache_path = self._csrf_cache_path()
        if not cache_path:
            return
        try:
            cache_path.write_text(json.dumps({'token': token, 'fetched_at': time.time()}))
        except Exception:
            pass

    def _invalidate_csrf_cache(self) -> None:
        """Delete on-disk CSRF cache (called on 403 CSRF failure)."""
        cache_path = self._csrf_cache_path()
        if cache_path and cache_path.exists():
            try:
                cache_path.unlink()
            except Exception:
                pass

    def fetch_csrf_token(self, force_refresh: bool = False):
        """Fetch CSRF token for write operations.

        For BTP Cloud (SAML) systems: uses /sap/bc/adt/compatibility/graph which
        requires authentication (unlike /discovery which is publicly accessible).
        Also checks/updates an on-disk cache so short-lived CLI processes reuse
        the same token across invocations (valid for the SAML session lifetime).

        Args:
            force_refresh: If True, skip the cache and fetch a new token from
                SAP. Callers that have just seen a 403 "CSRF token validation
                failed" response MUST pass True — a cached token within its TTL
                can still be invalid server-side (session killed, app server
                restart, etc.) and reading it back would cause the same 403 to
                repeat indefinitely.

        Raises:
            SAPConnectionError: If connection fails
            SAPAuthenticationError: If authentication fails
        """
        if force_refresh:
            self._invalidate_csrf_cache()
            self.csrf_token = None
        else:
            cached = self._load_csrf_from_cache()
            if cached:
                self.csrf_token = cached
                return cached

        is_saml = self._auth_provider and getattr(self._auth_provider, 'auth_type', '') == 'saml'
        csrf_endpoint = '/sap/bc/adt/compatibility/graph' if (is_saml or self._is_btp_cloud_url()) else '/sap/bc/adt/discovery'

        # /discovery serves ONE representation and rejects anything else. The
        # default Accept (adt.core.v1+xml) makes it answer 406
        # ExceptionResourceNotAcceptable "Accepted content types:
        # application/atomsvc+xml". Today that is survivable by accident: this
        # ICF stack still emits X-CSRF-Token on the 406, and the code below reads
        # the header without checking the status. Anything that rewrites a
        # non-2xx response -- a reverse proxy, a WAF, an F5 error page -- drops
        # the header instead, fetch_csrf_token returns None, and every write
        # fails 403 with no way back. Measured on NS4 2026-09-03:
        # core.v1+xml -> 406, atomsvc+xml -> 200, both carrying the token.
        # compatibility/graph (the SAML/BTP endpoint) is happy with the default.
        headers = self._get_headers(
            'application/atomsvc+xml' if csrf_endpoint.endswith('/discovery')
            else "application/vnd.sap.adt.core.v1+xml")
        headers['X-CSRF-Token'] = 'Fetch'

        try:
            response = self.session.get(
                f"{self.url}{csrf_endpoint}",
                headers=headers,
                timeout=self.timeout_short
            )

            if response.status_code == 401 or response.status_code == 403:
                raise SAPAuthenticationError(
                    f"Authentication failed for {self.url}. Check credentials."
                )
            elif response.status_code >= 500:
                raise SAPConnectionError(
                    f"SAP server error at {self.url}",
                    url=self.url,
                    status_code=response.status_code
                )

            self.csrf_token = response.headers.get('X-CSRF-Token')
            self.cookies = response.cookies
            self.session.cookies.update(response.cookies)

            if not self.csrf_token:
                raise SAPConnectionError(
                    "SAP answered the logon without a CSRF token",
                    url=f"{self.url}{csrf_endpoint}",
                    status_code=response.status_code,
                    response_text=(response.text or '')[:4000]
                )

            self._save_csrf_to_cache(self.csrf_token)
            return self.csrf_token

        except requests.exceptions.Timeout:
            raise SAPConnectionError(
                f"Connection timeout to {self.url}",
                url=self.url
            )
        except requests.exceptions.ConnectionError as e:
            raise SAPConnectionError(
                f"Cannot connect to SAP at {self.url}: {str(e)}",
                url=self.url
            )

    def _end_side_login(self, side) -> None:
        """Sign off the login one side request opened, before its cookie is dropped.

        Dropped only, it stayed open on SAP for 30 minutes: one per SQL. At 138 of them (S25,
        2026-12-26) a new process got no session and could neither lock nor push. Not behind
        SAML / SSO: there the sign-in is the person's own."""
        if self._session_is_restored():
            return
        try:
            import sap_signoff
            jar = {c.name: c.value for c in side.cookies if c.name.lower().startswith('sap_sessionid')}
            if jar:
                sap_signoff.sign_off({'cookies': jar, 'verify': side.verify},
                                     (self.url.rstrip('/'), '', self.client or ''))
        except Exception:  # noqa: BLE001 -- SAP ends it by itself
            pass

    def _stateless_request(self, method, url, headers=None, timeout=None, **kwargs):
        """A request that opens no stateful SAP context and joins none.

        A side session carries the main session's authentication cookies (SSO, SAML,
        session id) but never `sap-contextid`, and never sends the stateful header, so
        SAP starts and ends an internal session per request. For calls that hold no lock
        and need no transport (freestyle SQL); everything that locks stays on the main,
        stateful session. Falls back to the main session if the side one cannot be built.
        """
        import requests as _requests
        headers = dict(headers or self._get_headers())
        # _get_headers spells it lower-case, the lock paths capitalised: drop every
        # spelling, or the "stateless" request asks SAP for a stateful context.
        for k in [k for k in headers if k.lower() == 'x-sap-adt-sessiontype']:
            del headers[k]
        if timeout is None:
            timeout = self.timeout_default
        try:
            side = getattr(self, '_side_session', None)
            if side is None:
                side = _requests.Session()
                side.verify = self.session.verify
                side.proxies = dict(getattr(self.session, 'proxies', {}) or {})
                side.cert = getattr(self.session, 'cert', None)
                self._side_session, self._side_csrf = side, None
            # Authentication only: the SSO/SAML ticket travels, the session does not.
            # SAP_SESSIONID_<SID>_<client> is the security session; carrying it kept the
            # side requests inside the same internal session and the pool limit was hit
            # just the same (measured NS4 2026-11-11).
            for ck in self.session.cookies:
                n = ck.name.lower()
                if n != 'sap-contextid' and not n.startswith('sap_sessionid'):
                    side.cookies.set_cookie(ck)
            for attempt in range(2):
                if not self._side_csrf:
                    t = side.get(f'{self.url}/sap/bc/adt/discovery',
                                 headers={**{k: v for k, v in headers.items() if k.lower() != 'x-csrf-token'},
                                          'X-CSRF-Token': 'Fetch', 'Accept': 'application/atomsvc+xml'},
                                 timeout=self.timeout_short)
                    self._side_csrf = t.headers.get('x-csrf-token') or t.headers.get('X-CSRF-Token') or ''
                headers['X-CSRF-Token'] = self._side_csrf
                resp = side.request(method, url, headers=headers, timeout=timeout, **kwargs)
                self._end_side_login(side)
                for ck in list(side.cookies):
                    n = ck.name.lower()
                    if n == 'sap-contextid' or n.startswith('sap_sessionid'):
                        side.cookies.clear(ck.domain, ck.path, ck.name)
                # a fresh internal session needs a fresh token next time
                self._side_csrf = None
                if resp.status_code == 403 and 'CSRF' in (resp.text or '') and attempt == 0:
                    self._side_csrf = None
                    continue
                # A logon the side session cannot carry (SAML that needs the security
                # session, an expired ticket) answers 401 or a login page: use the main
                # session, which re-authenticates the way it always has.
                if resp.status_code == 401 or self._response_is_html(resp):
                    break
                return resp
            return self._request_with_csrf_retry(method, url, headers=headers, timeout=timeout, **kwargs)
        except Exception as exc:  # noqa: BLE001 - never worse than the old path
            if self.debug_enabled:
                self._debug(f"[DEBUG] stateless request fell back to the main session: {exc}")
            return self._request_with_csrf_retry(method, url, headers=headers, timeout=timeout, **kwargs)

    def _request_with_csrf_retry(self, method, url, headers=None, timeout=None, **kwargs):
        """Execute HTTP request with CSRF token management and automatic retry.

        Ensures a CSRF token exists before the request.  If the server responds
        with 403 + CSRF validation error, refreshes the token and retries once.

        Args:
            method: HTTP method string ('get', 'post', 'put', 'delete')
            url: Full URL to request
            headers: Pre-built headers dict (will be mutated on retry to
                     inject fresh CSRF token).  If *None*, ``_get_headers()``
                     is called automatically.
            timeout: Request timeout in seconds.  Defaults to
                     ``self.timeout_default``.
            **kwargs: Extra keyword arguments forwarded to
                      ``self.session.request()`` (e.g. ``data``, ``params``).

        Returns:
            ``requests.Response``
        """
        if not self.csrf_token:
            self.fetch_csrf_token()

        if headers is None:
            headers = self._get_headers()
        if timeout is None:
            timeout = self.timeout_default

        response = self.session.request(method, url, headers=headers, timeout=timeout, **kwargs)
        self._update_cookies(response)

        # Retry once on CSRF token expiry
        if response.status_code == 403 and 'CSRF' in response.text:
            if self.debug_enabled:
                self._debug(f"[DEBUG] CSRF token expired on {method.upper()} {url}, refreshing and retrying")
            self._invalidate_csrf_cache()
            self.fetch_csrf_token()
            headers['X-CSRF-Token'] = self.csrf_token
            response = self.session.request(method, url, headers=headers, timeout=timeout, **kwargs)
            self._update_cookies(response)

        return response

    def _is_btp_cloud_url(self):
        """Return True if the configured URL looks like a BTP Cloud / S/4HANA Cloud Public Edition host."""
        if not self.url:
            return False
        url_lower = self.url.lower()
        return any(pattern in url_lower for pattern in (
            '.s4hana.cloud.sap',
            '.hana.ondemand.com',
        ))

    @staticmethod
    def _response_is_html(response):
        """Return True if the response body appears to be an HTML login/redirect page instead of ADT XML."""
        ctype = response.headers.get('Content-Type', '').lower()
        if 'html' in ctype:
            return True
        body_start = response.text[:200].lstrip().lower()
        return body_start.startswith('<html') or body_start.startswith('<!doctype')

    def _require_xml_answer(self, response, what):
        """Raise when a 200 answer to a repository question is not SAP's XML.

        The parsers give an empty list for anything they cannot read, so a sign-in page
        became "nobody uses this object" (2026-12-22). An empty body is an empty answer."""
        if self._response_is_html(response):
            raise SAPSessionExpiredError(
                f"{what}: SAP answered with an HTML page (a sign-in page), not a result. This is "
                "NOT 'nothing found': run adt_logon, sign in again if it says so, then ask again.",
                status_code=response.status_code)
        body = (response.text or '').strip()
        if not body:
            return
        try:
            ET.fromstring(body)
        except ET.ParseError as exc:
            raise SAPADTError(f"{what}: SAP's answer could not be read ({exc}). This is NOT "
                              "'nothing found'.", status_code=response.status_code,
                              response_text=response.text[:2000])

    def _refuse_html_source(self, response, *args, **kwargs):
        """A source read (Accept text/plain) answered with an HTML page is a sign-in page,
        never source. Raised on the response itself so no reader -- get_object_source,
        includes, the --out backup -- can hand it on (2026-12-10, a Public Cloud backup
        held the IdP page). Probes ask for XML and still see the HTML themselves."""
        accept = (response.request.headers.get('Accept', '') if response.request else '').lower()
        if (response.status_code == 200 and accept.startswith('text/plain')
                and self._response_is_html(response)):
            if self._session_is_restored():
                msg = self._saml_expired_message()
            else:
                msg = ('SAP answered a source read with an HTML page (a sign-in page), not '
                       'source. Nothing was read and nothing may be written from it: run '
                       'adt_logon and sign in again before retrying.')
            raise SAPSessionExpiredError(msg, status_code=200,
                                         endpoint=getattr(response.request, 'path_url', None))
        return response

    SAML_PROBE = ("/sap/bc/adt/repository/informationsystem/search"
                  "?operation=quickSearch&query=CL_ABAP_TYPEDESCR&maxResults=1")

    def _saml_session_expired(self):
        """The status that shows the SAML session is gone (HTML page, redirect, 401), else 0.

        Any other answer, a network error included, is not taken as proof of an expired
        session: this only turns a false "successful" into an honest failure.
        """
        try:
            probe = self.session.get(f"{self.url}{self.SAML_PROBE}",
                                     headers=self._get_headers(accept_type='application/xml'),
                                     timeout=self.timeout_short, allow_redirects=False)
        except Exception:  # audit: empty-ok the probe only refines a logon that already answered
            return 0
        if probe.status_code in (301, 302, 303, 307, 401):
            return probe.status_code
        if probe.status_code == 200 and self._response_is_html(probe):
            return 200
        return 0

    def _saml_expired_message(self) -> str:
        cookies = getattr(self._auth_provider, 'cookies_file', None) or '.saml_cookies*.json'
        return ('SAML session expired: SAP answers with its sign-in page, although /discovery '
                f'(public on this system) answered. The cookies in {cookies} are no longer valid. '
                'Ask the consultant to sign in again in a browser: '
                'py <SCRIPTS_DIR>/login_saml_sso.py --cwd <project folder>. '
                'No server restart is needed: the server reads the new cookies at its next call. '
                'Restarting without signing in again does not help, it reads the same expired file.')

    def check_logon(self):
        """Lightweight connectivity/auth check.

        Tries multiple ADT endpoints in order (some SAP systems don't have
        the discovery service fully activated). Returns success if any
        endpoint is reachable with valid auth.

        BTP Cloud note: /sap/bc/adt/discovery is publicly reachable and returns
        HTTP 200 even without authentication. This method detects HTML SAML-redirect
        responses and reports them as auth failures rather than false successes.

        Returns:
            dict: {success: bool, status_code: int|None, message: str, btp_cloud: bool}
        """
        is_btp = self._is_btp_cloud_url()

        # Define endpoints with their required Accept headers
        endpoints_to_try = [
            ("/sap/bc/adt/discovery", "application/atomsvc+xml"),
            ("/sap/bc/adt", "application/vnd.sap.adt.core.v1+xml"),
            ("/sap/bc/adt/repository/nodestructure", "application/vnd.sap.adt.core.v1+xml"),
        ]

        for endpoint, accept_type in endpoints_to_try:
            try:
                response = self.session.get(
                    f"{self.url}{endpoint}",
                    headers=self._get_headers(accept_type=accept_type),
                    timeout=self.timeout_short,
                    allow_redirects=False
                )

                # Detect SAML redirect HTML masquerading as a 200 success
                if response.status_code == 200 and self._response_is_html(response):
                    return {
                        'success': False,
                        'status_code': 200,
                        'btp_cloud': is_btp,
                        'message': (
                            'Received HTML login page instead of ADT XML. '
                            'This system requires SAML SSO authentication. '
                            'Run login_saml_sso.py first to obtain session cookies, '
                            'then set ADT_SAML_COOKIES_FILE in .conn_adt.'
                        )
                    }

                # Success — but for BTP Cloud /discovery warn it may be a public endpoint
                if response.status_code in (200, 302):
                    saml = self._session_is_restored()
                    if saml and not is_btp:
                        # 2026-11-24: an on-premise system behind SAML answered /discovery
                        # without a session, so logon said "successful" on expired cookies
                        # while every read landed on the login page. Ask something that needs
                        # a session before saying so.
                        expired = self._saml_session_expired()
                        if expired:
                            return {'success': False, 'status_code': expired, 'btp_cloud': False,
                                    'saml_expired': True, 'message': self._saml_expired_message()}
                    if is_btp and endpoint == '/sap/bc/adt/discovery':
                        # /discovery is publicly reachable on BTP Cloud — do a second
                        # authenticated probe to confirm real session
                        try:
                            probe = self.session.get(
                                f"{self.url}/sap/bc/adt/compatibility/graph",
                                headers=self._get_headers(accept_type='application/xml'),
                                timeout=self.timeout_short,
                                allow_redirects=False
                            )
                            if self._response_is_html(probe):
                                return {
                                    'success': False,
                                    'status_code': 200,
                                    'btp_cloud': True,
                                    'message': (
                                        '[BTP Cloud] /discovery returned 200 but authenticated ADT probe returned '
                                        'HTML login page. Basic Auth is NOT supported on this BTP Cloud system. '
                                        'Run login_saml_sso.py to obtain SAML session cookies, '
                                        'then set ADT_SAML_COOKIES_FILE=.saml_cookies.json in .conn_adt.'
                                    )
                                }
                        except Exception:  # audit: empty-ok extra BTP probe; the logon itself already succeeded
                            pass
                    return {
                        'success': True,
                        'status_code': response.status_code,
                        'btp_cloud': is_btp,
                        'message': f'Logon successful (endpoint: {endpoint})'
                    }

                # Auth failures are definitive
                if response.status_code in (401, 403):
                    return {
                        'success': False,
                        'status_code': response.status_code,
                        'btp_cloud': is_btp,
                        'message': (
                            'Authentication failed (check ADT_SAP_USER/ADT_SAP_PASSWORD). '
                            'NOTE: the MCP server caches ONE client for its whole lifetime — '
                            'if you JUST edited .conn_adt, the running server still holds the '
                            'OLD credentials, so this 401 will repeat until you RESTART the MCP '
                            '(kill the adt_mcp_server.py process(es) + /reload-plugins), then '
                            're-probe with ping. Do NOT retry logon blindly: each failed attempt '
                            'counts toward SAP account lockout (login/fails_to_user_lock, often 5). '
                            'A 403 here (not 401) usually means authenticated-but-unauthorized — '
                            'check the user, not the password.'
                        )
                    }

                # 404/406 — try next endpoint
                if response.status_code in (404, 406):
                    continue

                continue

            except requests.exceptions.Timeout:
                return {'success': False, 'status_code': None, 'btp_cloud': is_btp,
                        'message': f'Connection timeout to {self.url}'}
            except requests.exceptions.ConnectionError as e:
                return {'success': False, 'status_code': None, 'btp_cloud': is_btp,
                        'message': f'Cannot connect to SAP at {self.url}: {str(e)}'}
            except Exception as e:
                return {'success': False, 'status_code': None, 'btp_cloud': is_btp,
                        'message': str(e)}

        return {
            'success': False,
            'status_code': None,
            'btp_cloud': is_btp,
            'message': 'No working ADT endpoints found'
        }

    def get_object_source(self, object_url, return_etag=False, version=None):
        """Get ABAP object source code

        Args:
            object_url: Object URL (e.g., '/sap/bc/adt/oo/classes/zcl_my_class')
            return_etag: If True, returns tuple (source, etag) for use with set_object_source
            version: Optional version to fetch — 'active' or 'inactive'.
                     When None, SAP returns the most recent version (inactive if one exists).
                     Use version='active' for post-activation verification (Bug 14 fix).

        Returns:
            str: ABAP source code (if return_etag=False)
            tuple: (source, etag) if return_etag=True - etag is required for PUT operations

        Raises:
            SAPADTObjectNotFoundError: If object doesn't exist
            SAPConnectionError: If connection fails
        """
        # Ensure /source/main suffix
        if not object_url.endswith('/source/main'):
            object_url = object_url.rstrip('/') + '/source/main'

        params = {}
        if version:
            params['version'] = version

        try:
            response = self.session.get(
                f"{self.url}{object_url}",
                headers=self._get_headers('text/plain'),
                params=params,
                timeout=self.timeout_short
            )

            if response.status_code == 404:
                object_name = unquote(object_url.rsplit('/source/main', 1)[0].rsplit('/', 1)[-1])
                raise SAPObjectNotFoundError(
                    message=f"Object not found: {object_name}",
                    status_code=404,
                    endpoint=object_url
                )
            elif response.status_code == 200:
                # Fix SAP's double line breaks (\r\r\n -> \n)
                source = response.text.replace('\r\r\n', '\n').replace('\r\n', '\n').replace('\r', '\n')

                if return_etag:
                    # ETag is REQUIRED for PUT operations (SAP checks If-Match header)
                    etag = response.headers.get('ETag') or response.headers.get('etag')
                    if self.debug_enabled:
                        self._debug(f"[DEBUG] get_object_source - ETag from response: {etag}")
                    return source, etag
                return source
            else:
                raise SAPADTError(
                    f"Failed to get source for {object_url}",
                    status_code=response.status_code,
                    endpoint=object_url,
                    response_text=(response.text or '')[:500]
                )

        except requests.exceptions.Timeout:
            raise SAPConnectionError(
                f"Timeout getting source from {object_url}",
                url=object_url
            )

    def list_class_includes(self, class_name):
        """The includes SAP advertises for a class, with the URI SAP gives for each.

        A class is not one source file. `source/main` is the global class only;
        local class definitions and implementations, macros and test classes each
        live behind their own endpoint. For a RAP behaviour pool that is the whole
        story -- main is a generated shell and every line of the handler is in the
        `implementations` include.

        The list is READ, never assumed. Measured live on S/4HANA 2023: a class
        without test classes does not advertise `testclasses`, and fetching it
        anyway returns 404. Equally, the URI is taken from SAP's own
        `abapsource:sourceUri` rather than built: the include endpoint is
        `.../includes/implementations` with NO `/source/main` suffix, which is not
        what the pattern for the class itself would lead you to write.

        Returns a list of {includeType, sourceUri, changedAt, changedBy}, `main`
        included, in the order SAP lists them. Empty list if the class resource
        cannot be read -- callers treat that as "no include information", never as
        "no includes".
        """
        url = f"{self.url}/sap/bc/adt/oo/classes/{adt_name(class_name)}"
        try:
            response = self.session.get(
                url, headers=self._get_headers('application/*'),
                timeout=self.timeout_short)
        except requests.exceptions.RequestException:
            return []
        if response.status_code != 200:
            return []

        def attr(element, name):
            m = re.search(rf'{name}="([^"]*)"', element)
            return m.group(1) if m else ''

        out = []
        for element in re.findall(r'<[A-Za-z]*:?include\b[^>]*>', response.text):
            itype = attr(element, 'includeType')
            uri = attr(element, 'sourceUri')
            if not itype or not uri:
                continue
            out.append({
                'includeType': itype,
                'sourceUri': uri,
                'changedAt': attr(element, 'adtcore:changedAt'),
                'changedBy': attr(element, 'adtcore:changedBy'),
            })
        return out

    def get_class_include_source(self, class_name, source_uri):
        """Fetch one class include, addressed by the sourceUri SAP advertised.

        Never build this URI. See list_class_includes() for why.
        """
        url = (f"{self.url}/sap/bc/adt/oo/classes/{adt_name(class_name)}/"
               f"{source_uri.lstrip('/')}")
        response = self.session.get(
            url, headers=self._get_headers('text/plain'),
            timeout=self.timeout_short)
        if response.status_code != 200:
            raise SAPADTError(
                f"Failed to read include {source_uri} of {class_name}",
                status_code=response.status_code,
                endpoint=url,
                response_text=(response.text or '')[:300])
        return (response.text.replace('\r\r\n', '\n')
                .replace('\r\n', '\n').replace('\r', '\n'))

    def revision_feed_url(self, object_url, include='main'):
        """The versions feed of an object (or of one class include), from its own metadata.

        Links are relative ("includes/main/versions", "source/main/versions"), so they
        are resolved against the object. Falls back to <object>/source/main/versions.
        """
        response = self._stateless_request(
            'get', f"{self.url}{object_url}", headers=self._get_headers('application/xml, */*'))
        if response.status_code == 404:
            raise SAPObjectNotFoundError(f"Object not found: {object_url}", status_code=404,
                                         endpoint=object_url)
        hrefs = revision_links(response.text)
        pick = next((h for h in hrefs if f"/{include}/" in f"/{h}"), '')
        if not pick and include != 'main':
            parts = sorted({h.split('/')[-2] for h in hrefs if h.count('/') >= 1})
            raise SAPADTError(f"{object_url} has no '{include}' part with a version history "
                              f"(parts: {', '.join(parts) or 'none'})", status_code=404)
        if not pick and hrefs:
            pick = hrefs[0]   # a DDLS has one feed, at <object>/versions
        if not pick:
            pick = 'source/main/versions'
        if pick.startswith('/'):
            return pick
        if pick.startswith('./'):
            # BDEF writes it relative to the collection: "./<name>/source/main/versions"
            from urllib.parse import urljoin
            return urljoin(object_url, pick)
        return f"{object_url.rstrip('/')}/{pick}"   # classes: relative to the object

    def get_object_revisions(self, object_url, include='main'):
        """An object's version history: [{id, author, date, versionTitle, transport, uri}].

        Until 2026-11-12 this looked for `<link` in the metadata while SAP writes
        `<atom:link`, so it returned [] for every object and four skills read "no
        history". A feed SAP refuses is now an error, never an empty history.
        Feed parsing follows ARC-1 1.10.1 `adt/revision-feed.js` (MIT, Copyright (c)
        2025-2026 Alice Vinogradova and contributors).
        """
        feed_url = self.revision_feed_url(object_url, include)
        response = self._stateless_request(
            'get', f"{self.url}{feed_url}", headers=self._get_headers('application/atom+xml;type=feed'))
        if response.status_code != 200:
            raise SAPADTError("Version history could not be read", status_code=response.status_code,
                              response_text=response.text[:2000])
        revisions = parse_revision_feed(response.text)
        if revisions is None:
            raise SAPADTError("Unexpected version history response (this is not an empty history)",
                              status_code=response.status_code, response_text=response.text[:2000])
        return revisions

    def get_revision_source(self, uri):
        """The source text of one version (its `uri` from get_object_revisions)."""
        response = self._stateless_request('get', f"{self.url}{uri}",
                                           headers=self._get_headers('text/plain'))
        if response.status_code != 200:
            raise SAPADTError("Version source could not be read", status_code=response.status_code,
                              response_text=response.text[:2000])
        return response.text

    def get_active_include_source(self, feed_url):
        """Active source behind a versions feed: the feed URL without '/versions'."""
        base = feed_url[:-len('/versions')] if feed_url.endswith('/versions') else feed_url
        # A class's main part is read at /source/main although its feed is under
        # /includes/main; the other parts are read where their feed is.
        if base.endswith('/includes/main'):
            base = base[:-len('/includes/main')] + '/source/main'
        # DDLS/DCLS keep their feed on the object itself (<object>/versions).
        if '/source/' not in base and '/includes/' not in base:
            base = base.rstrip('/') + '/source/main'
        response = self._stateless_request('get', f"{self.url}{base}",
                                           headers=self._get_headers('text/plain'))
        if response.status_code != 200:
            raise SAPADTError("Active source could not be read", status_code=response.status_code,
                              response_text=response.text[:2000])
        return response.text

    def _note_replaced_pending(self, object_url, pending, active, new=None):
        """Remember a saved, not activated version this write is about to replace.

        `replaced_pending` = {'text', 'own'}; own: it is what this session itself uploaded
        last. The first one seen stays until the caller resets it to None before a push.
        Text equal to `new`, the one being written, is replaced by nothing; nor is the text
        an edit was built on (`edit_base`, set by the edit tools): it is inside the new one."""
        def flat(text):
            return (text or '').replace('\r\n', '\n').strip()
        if getattr(self, 'replaced_pending', None) or flat(pending) in (
                flat(active), flat(new), flat(getattr(self, 'edit_base', None))):
            return
        mine = getattr(self, '_last_put', {}).get(object_url)
        self.replaced_pending = {'text': pending, 'own': mine is not None and flat(mine) == flat(pending)}

    def set_object_source(self, object_url, source_code, lock_handle, transport=None, etag=None, max_retries=5):
        """Push ABAP object source code to SAP. True when SAP took it; raises otherwise.

        One PUT, with the lock handle and the request (`corrNr`) in the query: see the
        comment at the PUT for why the request is never sent, or left out, another way.

        IMPORTANT: SAP requires If-Match header with ETag for PUT operations on classes.
        If etag is not provided, this method will fetch it automatically.

        Updated to match abap-adt-api pattern: lockHandle is passed as query parameter.
        """
        # Ensure /source/main suffix
        if not object_url.endswith('/source/main'):
            object_url = object_url.rstrip('/') + '/source/main'

        # A table or structure source goes up WITHOUT If-Match. NR4 (SAP_BASIS 756
        # SP03, 2026-12-15) dumps on a DDIC source PUT that carries one
        # (CALL_METHOD_CONFLICT_TYPE in CL_SBD_STRUCTURE_OBJDATA); the dump ends the
        # stateful session, the lock goes with it and every retry reads 423
        # "invalid lock handle". Same lock, same source, no If-Match: 200, no dump
        # (NR4 $TMP probes). The lock already keeps other writers out; the ETag only
        # guarded "changed since I read it", which for these two types is not worth
        # a system that cannot be written at all. Every other type keeps it.
        no_etag = bool(DDIC_SOURCE_NO_ETAG.search(object_url))
        if no_etag:
            etag = None

        # CRITICAL: Get ETag if not provided - SAP requires If-Match header for class updates!
        # See CL_KU_CLASS_REST_HANDLER.put() which raises cx_adt_res_invalid_etag if missing
        # BUG FIX: When an inactive version exists (e.g. from interrupted push+activate),
        # SAP validates against the INACTIVE version's ETag, not the active one.
        # We must try the inactive ETag first, then fall back to active.
        if not etag and not no_etag:
            if self.debug_enabled:
                self._debug("[DEBUG] set_object_source - ETag not provided, fetching from server...")
            try:
                source_url_for_etag = object_url
                # Try inactive version first (has the most recent ETag when stale inactive exists)
                try:
                    resp_inactive = self.session.get(
                        f"{self.url}{source_url_for_etag}",
                        headers=self._get_headers('text/plain'),
                        params={'version': 'inactive'},
                        timeout=self.timeout_short
                    )
                    if resp_inactive.status_code == 200:
                        inactive_etag = resp_inactive.headers.get('ETag') or resp_inactive.headers.get('etag')
                        if inactive_etag:
                            if self.debug_enabled:
                                self._debug(f"[DEBUG] set_object_source - Inactive ETag found: {inactive_etag}")
                            # Also get active ETag to compare
                            resp_active = self.session.get(
                                f"{self.url}{source_url_for_etag}",
                                headers=self._get_headers('text/plain'),
                                params={'version': 'active'},
                                timeout=self.timeout_short
                            )
                            active_etag = None
                            if resp_active.status_code == 200:
                                active_etag = resp_active.headers.get('ETag') or resp_active.headers.get('etag')
                            if active_etag and inactive_etag != active_etag:
                                if self.debug_enabled:
                                    self._debug(f"[DEBUG] set_object_source - STALE INACTIVE detected! "
                                                f"Active ETag: {active_etag}, Inactive ETag: {inactive_etag}. Using inactive.")
                                self._note_replaced_pending(object_url, resp_inactive.text, resp_active.text, source_code)
                                etag = inactive_etag
                            else:
                                etag = inactive_etag  # Same or only inactive exists
                except Exception as e_inactive:
                    if self.debug_enabled:
                        self._debug(f"[DEBUG] set_object_source - Inactive version check failed: {str(e_inactive)[:100]}")
                # Fall back to active version ETag if inactive didn't yield one
                if not etag:
                    base_url = object_url.replace('/source/main', '')
                    _, etag = self.get_object_source(base_url, return_etag=True)
                if self.debug_enabled:
                    self._debug(f"[DEBUG] set_object_source - Final ETag for If-Match: {etag}")
            except Exception as e:
                if self.debug_enabled:
                    self._debug(f"[DEBUG] set_object_source - Failed to get ETag: {str(e)[:100]}")
                # Continue without ETag - some systems may not require it

        self._last_put = {**getattr(self, '_last_put', {}), object_url: source_code}

        headers = self._get_headers('text/plain', 'text/plain')

        # CRITICAL: Add If-Match header with ETag - required by SAP for class updates!
        if etag:
            headers['If-Match'] = etag

        # The lock handle and the request go in the query, and the request goes ONLY there.
        # SAP reads corrNr and no header (IF_ADT_URI_QUERY_PARAMETERS). Until 2026-12-23 the
        # first PUT carried the number in an X-sap-adt-transport header and the last one
        # carried none: to SAP both name no request. Measured on NS4 (816) with a class in no
        # open request: refused with 409 and two generated requests left behind; the same PUT
        # with corrNr was recorded in the named request. A refusal is therefore final -- there
        # is no second way to say it, only a way to lose the request.
        params = {}
        if lock_handle and lock_handle not in ['NO_LOCK_SUPPORT', 'IMPLICIT_LOCK', None, '']:
            params['lockHandle'] = lock_handle
        if transport:
            params['corrNr'] = transport

        response = self._request_with_csrf_retry(
            'put', f"{self.url}{object_url}",
            headers=headers,
            data=source_code.encode('utf-8'),
            params=params,
        )
        if self.debug_enabled:
            self._debug(f"[DEBUG] set_object_source - PUT corrNr={transport or '(none)'}: {response.status_code}")

        # Check for 423 lock error when we have NO_LOCK_SUPPORT
        if (response.status_code == 423 and
            lock_handle == 'NO_LOCK_SUPPORT' and
            ('lockHandle' in response.text or 'invalid lock' in response.text.lower())):

            if self.debug_enabled:
                self._debug("[DEBUG] set_object_source - Got 423 lock error with NO_LOCK_SUPPORT")
                self._debug("[DEBUG] set_object_source - SAP requires explicit lock but endpoint unavailable")
                self._debug("[DEBUG] set_object_source - This is a fundamental limitation, cannot proceed via ADT")

            # This is a hard error - SAP requires locks but we can't get them via ADT
            raise SAPLockError(
                f"Cannot edit object via ADT on this SAP system. "
                f"The system requires explicit locking but doesn't support ADT lock endpoints. "
                f"Please use SAP GUI (SE24/SE80) to edit this object. "
                f"Error: {response.text[:200]}",
                status_code=response.status_code,
                response_text=response.text[:4000]
            )

        if response.status_code in [200, 201, 204]:
            return True

        # Handle 412 Precondition Failed (ETag mismatch) - retry with inactive ETag
        if response.status_code == 412 and not no_etag:
            if self.debug_enabled:
                self._debug(f"[DEBUG] set_object_source - 412 ETag mismatch, attempting inactive ETag retry")
            try:
                resp_inact = self.session.get(
                    f"{self.url}{object_url}",
                    headers=self._get_headers('text/plain'),
                    params={'version': 'inactive'},
                    timeout=self.timeout_short
                )
                if resp_inact.status_code == 200:
                    retry_etag = resp_inact.headers.get('ETag') or resp_inact.headers.get('etag')
                    if retry_etag and retry_etag != etag:
                        if self.debug_enabled:
                            self._debug(f"[DEBUG] set_object_source - Retrying with inactive ETag: {retry_etag}")
                        headers['If-Match'] = retry_etag
                        retry_resp = self._request_with_csrf_retry(
                            'put', f"{self.url}{object_url}",
                            headers=headers,
                            data=source_code.encode('utf-8'),
                            params=params,
                        )
                        if retry_resp.status_code in [200, 201, 204]:
                            if self.debug_enabled:
                                self._debug("[DEBUG] set_object_source - SUCCESS with inactive ETag retry")
                            return True
                        response = retry_resp   # this is SAP's answer to the current version
            except Exception as e_retry:
                if self.debug_enabled:
                    self._debug(f"[DEBUG] set_object_source - 412 retry failed: {str(e_retry)[:100]}")

        # CTS object-lock save failure (HTTP 500): the object's include (e.g. LIMU CPUB)
        # is locked in an open request/task. Surface SAP's real message (which the
        # retry adapter used to hide) with actionable SE03 guidance.
        if response.status_code == 500 and (
            'ExceptionResourceSaveFailure' in response.text
            or 'is locked in request' in response.text
            or 'locked in request' in response.text
            or 'bloke edildi' in response.text          # TR: "...talebinde bloke edildi"
        ):
            obj_short = unquote(object_url.rsplit('/source/main', 1)[0].rsplit('/', 1)[-1]).upper()
            raise SAPLockError(
                "Source save failed: the object is locked in a transport request/task "
                "(a CTS object lock in E071K — NOT an enqueue/SM12 lock, and NOT clearable "
                "by clear_lock.py).\n"
                f"SAP message: {response.text[:400]}\n\n"
                "Fix: SE03 -> Transport Organizer Tools -> 'Unlock Objects (Expert Tool)', "
                f"unlock object {obj_short} (or release the owning task), then retry the push.\n"
                f"Find the owning task: SELECT TRKORR,STRKORR,OBJECT,OBJ_NAME FROM E071 "
                f"WHERE OBJ_NAME LIKE '{obj_short}%' — the open task has TRSTATUS='D'.",
                status_code=500,
                response_text=response.text[:4000],
            )

        raise SAPADTError(
            f"Source NOT written: SAP refused the write ({response.status_code}): {response.text[:300]}",
            status_code=response.status_code,
            response_text=response.text[:4000]
        )

    def set_include_source(self, include_url, source_code, lock_handle, transport=None, etag=None):
        """PUT source code directly to a method-level include URL.

        Unlike set_object_source(), this method does NOT append '/source/main'.
        Use for method-include fallback when activation fails with "Implementation missing".

        The include_url should point to the specific include endpoint, e.g.:
            /sap/bc/adt/oo/classes/ZCL_FOO/includes/implementations/MY_METHOD

        Args:
            include_url: ADT path to the include (no base URL, no /source/main suffix)
            source_code: Method body to PUT (full METHOD...ENDMETHOD block)
            lock_handle: Active lock handle from lock_object()
            transport: Transport corrNr (same transport as for source/main PUT)
            etag: If-Match ETag; fetched automatically from include URL if None
        """
        # Auto-fetch ETag from the include URL if not provided
        if not etag:
            try:
                resp = self.session.get(
                    f"{self.url}{include_url}",
                    headers=self._get_headers('text/plain'),
                    timeout=self.timeout_short
                )
                if resp.status_code == 200:
                    etag = resp.headers.get('ETag') or resp.headers.get('etag')
                    if self.debug_enabled:
                        self._debug(f"[DEBUG] set_include_source - Fetched ETag: {etag}")
            except Exception as e:
                if self.debug_enabled:
                    self._debug(f"[DEBUG] set_include_source - ETag fetch failed: {str(e)[:80]}")

        headers = self._get_headers('text/plain', 'text/plain; charset=utf-8')
        headers['X-sap-adt-sessiontype'] = 'stateful'
        if etag:
            headers['If-Match'] = etag

        params = {'lockHandle': lock_handle}
        if transport:
            params['corrNr'] = transport

        if self.debug_enabled:
            self._debug(f"[DEBUG] set_include_source - PUT {include_url}, transport={transport}, etag={etag}")

        response = self.session.put(
            f"{self.url}{include_url}",
            headers=headers,
            params=params,
            data=source_code.encode('utf-8'),
            timeout=self.timeout_default
        )
        self._update_cookies(response)

        if response.status_code in (200, 204):
            return True
        else:
            raise SAPADTError(
                f"Method include PUT failed ({response.status_code}): {response.text[:300]}",
                status_code=response.status_code,
                response_text=response.text[:4000]
            )

    def _extract_lock_handle(self, response):
        """Extract lock handle from a lock response (header or XML body).

        Args:
            response: requests.Response from a lock endpoint

        Returns:
            Lock handle string or None
        """
        # Priority 1: Check response header
        lock_handle = response.headers.get('X-sap-adt-lockHandle')
        if lock_handle:
            return lock_handle

        # Priority 2: Regex on XML body
        match = re.search(r'<LOCK_HANDLE>([^<]+)</LOCK_HANDLE>', response.text)
        if match:
            return match.group(1)

        # Priority 3: Full XML parse
        try:
            root = ET.fromstring(response.text)
            for elem in root.iter():
                if 'LOCK_HANDLE' in elem.tag and elem.text:
                    return elem.text
        except ET.ParseError:  # audit: empty-ok None = no handle; the lock caller raises
            pass

        return None

    def _extract_lock_xml_field(self, response, field_name):
        """Extract a named field from a lock response XML body (e.g. CORRNR, LOCK_HANDLE).

        Args:
            response: requests.Response from a lock endpoint
            field_name: XML element name to extract (e.g. 'CORRNR')

        Returns:
            Field value string or None
        """
        # Regex on XML body (fast path)
        match = re.search(rf'<{re.escape(field_name)}>([^<]+)</{re.escape(field_name)}>', response.text)
        if match:
            return match.group(1).strip()

        # Full XML parse (handles namespace prefixes)
        try:
            root = ET.fromstring(response.text)
            for elem in root.iter():
                local = elem.tag.split('}')[-1] if '}' in elem.tag else elem.tag
                if local == field_name and elem.text:
                    return elem.text.strip()
        except ET.ParseError:  # audit: empty-ok None = field absent
            pass

        return None

    def _table_rows(self, sql, rows=100):
        """The rows of a freestyle SELECT as dicts by column name; raises when SAP refuses.

        The one reader for the engine's own table reads. Four functions here each parsed
        the answer by hand; three looked for the cells directly under <columns>, where SAP
        never puts them (they sit in <dataSet>), so a successful read looked like "no rows"
        for as long as they existed (NS4, 2026-12-22). They also ran in the stateful
        session, where the 37th query dumps (see run_query).
        """
        root = ET.fromstring(self.run_query(sql, row_number=rows))
        dp = '{http://www.sap.com/adt/dataPreview}'
        cols = {}
        for col in root.iter(f'{dp}columns'):
            meta = col.find(f'{dp}metadata')
            if meta is not None:
                cols[meta.get(f'{dp}name', '')] = [(d.text or '').strip()
                                                   for d in col.iter(f'{dp}data')]
        n = max((len(v) for v in cols.values()), default=0)
        return [{k: (v[i] if i < len(v) else '') for k, v in cols.items()} for i in range(n)]

    def _request_parent(self, trkorr):
        """E070.STRKORR of `trkorr`: the request a TASK belongs to. '' for a request, for
        an unknown number, or when the read fails -- callers treat '' as "not the same
        request", so a failed read can only keep a refusal, never create an acceptance."""
        tr = (trkorr or '').upper().strip()
        if not re.fullmatch(r'[A-Z0-9]{3}K\d{6}', tr):
            return ''
        # Cached for the session: a request's parent never changes.
        cache = self.__dict__.setdefault('_request_parent_cache', {})
        if tr not in cache:
            try:
                rows = self._table_rows(f"SELECT STRKORR FROM E070 WHERE TRKORR = '{tr}'", 1)
            except Exception:
                return ''   # a failed read is not an answer: ask again next time
            cache[tr] = rows[0].get('STRKORR', '').upper() if rows else ''
        return cache[tr]

    def write_lock_refusal(self, lock_text, transport, name):
        """Why a hand-built write lock must not be followed by its PUT, or '' to go on.

        The rule lock_object applies when SAP names a request: neither the one asked for nor
        the request of that task -> stop. A lock that names none goes on: the PUT carries corrNr
        and SAP records the change there (measured on SAP_BASIS 816, 2026-12-04: a message class
        and a data element whose requests were all released went into the given request, with no
        request of SAP's own). No transport (an object that takes no request) is always ''."""
        tr = (transport or '').strip().upper()
        if not tr:
            return ''
        corr = (parse_lock_result(lock_text).get('corrnr') or '').upper()
        if not corr or corr == tr or self._request_parent(tr) == corr:
            return ''
        foreign = (" It is another developer's request."
                   if '<IS_LINK_UP>X</IS_LINK_UP>' in (lock_text or '') else '')
        return (f"SAP assigned {name} to request {corr}, not {tr}.{foreign} Nothing was "
                f"written: pass {corr} if it is yours, else agree it with its owner.")

    def _verify_and_return_lock(self, response, object_url, transport, label=''):
        """Extract lock handle + CORRNR + IS_LINK_UP from a successful (200) lock response.

        Stores:
          self._last_lock_corrnr          — SAP-assigned transport (authoritative)
          self._last_lock_is_link_up      — 'X' if object is in a FOREIGN transport
          self._last_lock_effective_transport — transport caller should use for PUT

        CORRNR semantics (confirmed from SAP source: CL_ADT_CTS_MANAGEMENT.get_transport_info):
          - SAP always returns the K-type WORKBENCH REQUEST number (e.g. FIDK901507)
          - NOT the S-type child task (SAP handles that internally)
          - In the normal case CORRNR == the transport we requested

        IS_LINK_UP semantics (confirmed from SAP source: is_obj_recorded_in_foreign_req):
          - IS_LINK_UP='X' means the object is recorded in a FOREIGN transport request
            where the current user has NO task (another developer's transport)
          - IS_LINK_UP=empty means the current user HAS a task in the transport (safe)
          - IMPORTANT: IS_LINK_UP='X' is NOT "S-type child task" — that was incorrect
            (S-type tasks return K-type in CORRNR which always matches, IS_LINK_UP=empty)

        If CORRNR != transport:
          - IS_LINK_UP='X' → FOREIGN transport (another developer's) → fail fast
          - the requested number is a TASK whose request (E070.STRKORR) is CORRNR → the
            same request: accepted. CORRNR always names the K request, so a caller who
            passes their own task (the shared-request case: the lead's request, my task
            under it) used to be stopped here for asking for exactly where SAP records it.
          - IS_LINK_UP=empty otherwise → a different request → fail fast

        Returns:
            lock_handle string, or 'IMPLICIT_LOCK' when SAP omits it.
        """
        lock_handle = self._extract_lock_handle(response)
        corrnr_actual = self._extract_lock_xml_field(response, 'CORRNR')
        is_link_up = self._extract_lock_xml_field(response, 'IS_LINK_UP')

        self._last_lock_corrnr = corrnr_actual
        self._last_lock_is_link_up = is_link_up
        self._last_lock_effective_transport = corrnr_actual or transport

        prefix = f"[DEBUG] lock_object{(' ' + label) if label else ''}"
        if self.debug_enabled:
            self._debug(
                f"{prefix} - lock_handle: {(lock_handle or '')[:50]}... "
                f"CORRNR: {corrnr_actual}, IS_LINK_UP: {is_link_up}"
            )

        if corrnr_actual and transport and corrnr_actual.upper() != transport.upper():
            # 2026-10-19: the caller passed THEIR TASK and SAP names its request. That is
            # the same request -- SAP records the change in that task -- and stopping
            # here sent a consultant to "ask the owner" for permission they already had.
            # Only that shape is accepted: an unrelated request still stops below, and so
            # does any number whose parent cannot be read (unknown is not "same").
            if is_link_up != 'X':
                parent = self._request_parent(transport)
                if parent and parent.upper() == corrnr_actual.upper():
                    print(f"      [INFO] {transport.upper()} is your task in request "
                          f"{corrnr_actual}; SAP records the change there (same request).")
                    return lock_handle or 'IMPLICIT_LOCK'
            # CORRNR mismatch: SAP assigned a different transport than requested.
            # Fail fast in both cases — no PUT attempted, no ghost E071 entry written.
            print(f"\n[TRANSPORT MISMATCH] SAP assigned transport: {corrnr_actual}")
            print(f"[TRANSPORT MISMATCH] Requested transport  : {transport}")
            try:
                actual_handle = lock_handle or 'IMPLICIT_LOCK'
                if actual_handle and actual_handle != 'IMPLICIT_LOCK':
                    self.unlock_object(object_url, actual_handle)
                    print(f"[OK] Lock released to prevent ghost transport.")
            except Exception:
                print(f"[WARNING] Could not release lock — use SM12 to clear it manually.")

            if is_link_up == 'X':
                # IS_LINK_UP='X': object is in a FOREIGN transport — another developer's.
                # Source: CL_ADT_CTS_MANAGEMENT.is_obj_recorded_in_foreign_req() returns
                # abap_true when current user has NO task in the transport holding the lock.
                raise SAPLockError(
                    f"Object is recorded in FOREIGN transport {corrnr_actual} (IS_LINK_UP=X).\n\n"
                    f"This transport belongs to another developer — pushing to it would\n"
                    f"inject your changes without the owner's knowledge.\n\n"
                    f"Fix:\n"
                    f"  1. SE01/SE09 → open transport {corrnr_actual} → remove object entry\n"
                    f"     (only if authorised — coordinate with the transport owner)\n"
                    f"  2. SM12 → release enqueue lock for this object if any\n"
                    f"  3. Retry the push with transport {transport}\n\n"
                    f"[ACTION REQUIRED] STOP. Do NOT retry automatically. Report to user.",
                    status_code=409,
                    response_text=response.text[:4000]
                )
            else:
                # IS_LINK_UP='' does NOT mean "a different transport of the same
                # user". Per is_obj_recorded_in_foreign_req it means the caller
                # HOLDS A TASK in the request that holds the object -- and on a
                # shared request that request belongs to the lead, not to the
                # caller. This branch used to say "your own transport", which on
                # NS4 named D_ONERO's NS4K900214 to the person who did not own it
                # (2026-08-21, addendum 2 of the transport-pin proposal). The two
                # readings differ in exactly the shared-request shape, which is
                # the shape that actually bites.
                raise SAPLockError(
                    f"SAP assigned transport {corrnr_actual} but {transport} was requested.\n\n"
                    f"You HOLD A TASK in {corrnr_actual} (IS_LINK_UP is empty), so SAP\n"
                    f"attributes the object there and overrides the corrNr hint. That is\n"
                    f"NOT the same as {corrnr_actual} being yours: on a shared request the\n"
                    f"K-request belongs to the lead and you own only your task under it.\n\n"
                    f"Fix:\n"
                    f"  1. Find out whose it is before touching it:\n"
                    f"     SELECT as4user FROM e070 WHERE trkorr = '{corrnr_actual}'\n"
                    f"  2. Yours: SE01/SE09 → open {corrnr_actual} → move/delete the object\n"
                    f"     entry, SM12 → release the enqueue lock, retry with {transport}\n"
                    f"  3. A colleague's: use {corrnr_actual} deliberately, or coordinate\n"
                    f"     with the owner. Do NOT move an object out of someone else's\n"
                    f"     request.\n\n"
                    f"  Diagnostic: SELECT STRKORR FROM E070 WHERE TRKORR = '{corrnr_actual}'\n"
                    f"  (STRKORR shows parent K-type request if {corrnr_actual} is a task)",
                    status_code=409,
                    response_text=response.text[:4000]
                )
        else:
            if corrnr_actual:
                print(f"      [INFO] SAP-assigned transport (CORRNR): {corrnr_actual}")
            else:
                print(f"      [INFO] SAP did not return CORRNR in lock response (cannot verify transport assignment)")

        return lock_handle or 'IMPLICIT_LOCK'

    # SAP transport request: 3-char system id (letter first, digits allowed after,
    # e.g. DS4, NS4) + 'K' + the number. The previous pattern demanded [A-Z]{3}
    # followed by digits, which cannot match DS4K900067 at all -- it only ever
    # matched through its own [A-Z0-9]{8,} fallback, which also matches any long
    # token that happens to follow the word "transport".
    _TRKORR_RE = re.compile(r'\b([A-Z][A-Z0-9]{2}K\d{5,})\b')

    def _transport_conflict_message(self, object_url, requested, response_text):
        """Explain a 409 by asking CTS who holds the object, not by reading prose.

        The old message guessed the holder with a regex over SAP's response and then
        recommended the most invasive repair first: clear the enqueue lock in SM12,
        then move the object between requests in SE09. On a customer system in
        2026-08 that advice cost an afternoon. What actually worked was the option
        it never mentioned -- the object was already recorded in the caller's OWN
        request, a different one from the session pin, and passing that request
        made the write succeed with nothing to repair.

        So: ask `transportchecks` (authoritative, read-only, the same source
        adt_transport_check uses), lead with the cheap fix, and separate the two
        kinds of lock -- a CTS request binding is released in SE03, never SM12.
        """
        holder = owner = None
        foreign = False
        try:
            chk = self.transport_check(object_url)
            for lock in ((chk or {}).get('locks') or []):
                if lock.get('trkorr'):
                    holder = lock['trkorr']
                    owner = lock.get('as4user') or ''
                    foreign = bool(lock.get('foreign'))
                    break
        except Exception:
            pass                      # falls through to the response-text guess

        source = 'CTS'
        if not holder:
            m = self._TRKORR_RE.search(response_text or '')
            holder, source = (m.group(1) if m else None), 'response text'

        if self.debug_enabled:
            self._debug(f"[DEBUG] lock_object 409 - holder={holder} via {source}, "
                        f"requested={requested}, foreign={foreign}")

        head = (f"Object is already recorded in transport {holder}"
                f"{' (owner ' + owner + ')' if owner else ''}"
                if holder else "Object is locked under a transport this call could not identify")
        lines = [f"{head}; this call sent {requested or 'no transport'}.", ""]

        if holder and not foreign:
            lines += [
                f"That request is yours, so the cheap fix is to use it:",
                f"  pass transport='{holder}' on this call, or adt_set_transport('{holder}').",
                f"Nothing needs repairing -- an object may only be recorded in one",
                f"modifiable request at a time, and it is already in one of yours.",
                ""]
        elif holder and foreign:
            lines += [
                f"That request belongs to {owner or 'another user'}. Do not take it over.",
                f"Either have them release it, or ask them to add your change to it.",
                ""]

        lines += [
            "If the object genuinely has to move requests, that is the expensive path:",
            f"  SE03 -> Transport Organizer Tools -> Unlock Objects, for the CTS binding",
            f"  (SM12 clears an ENQUEUE lock, which is a different thing and will not",
            f"  release a request binding).",
            "",
            "Diagnose before retrying: adt_transport_check(name=..., object_type=...)",
            "reports the holder directly. A blind retry can spawn a ghost transport."]
        return "\n".join(lines)

    def lock_object(self, object_url, access_mode='MODIFY', transport=None, max_attempts=4, allow_no_transport=False):
        """
        Lock an ABAP object with multiple fallback strategies.

        Tries different locking mechanisms in order:
        1. Standard REST lock endpoint (/sap/bc/adt/locks)
        2. Core object lock endpoint (/sap/bc/adt/core/objectlock)
        3. Object-specific lock (via object URL with _action=LOCK)
        4. Implicit locking (no explicit lock, relies on stateful session)
        5. Return 'NO_LOCK_SUPPORT' if all attempts fail

        Note: Some SAP systems may not support the explicit lock endpoint.
        In those cases, this function returns a placeholder lock handle
        and operations proceed without explicit locking.

        IMPORTANT: Always pass the target transport so SAP CTS registers the lock
        under the correct transport (corrNr). Without corrNr, SAP auto-creates a
        new transport which causes 409 deadlock conflicts on subsequent pushes.

        Args:
            object_url: URL of the object to lock
            access_mode: 'MODIFY' or 'READ'
            transport: Transport request number (corrNr). If provided, the lock is
                       registered under this transport, preventing SAP from creating
                       a ghost transport automatically.
            max_attempts: Maximum number of lock strategies to try

        Returns:
            Lock handle string, or 'NO_LOCK_SUPPORT' if locks not available
        """
        if self.debug_enabled:
            self._debug(f"[DEBUG] lock_object - URL: {object_url}, access_mode: {access_mode}")

        # WORKFLOW GUARD: Hard stop when transport is missing.
        # Without corrNr, SAP CTS auto-creates a ghost transport during lock which
        # causes 409 deadlocks on the subsequent set_object_source()/delete call.
        # allow_no_transport=True is reserved for cleanup-only callers (clear_enqueue_lock)
        # that do lock→unlock with no write in between and therefore won't trigger a CTS entry.
        if not transport and not allow_no_transport:
            raise SAPADTError(
                "[TRANSPORT REQUIRED] lock_object() must be called with a transport (corrNr).\n"
                "\n"
                "Without corrNr, SAP CTS auto-creates a ghost transport and registers the lock\n"
                "under it. The subsequent set_object_source() with the real transport gets 409.\n"
                "\n"
                "Fix — resolve transport BEFORE locking, then pass it:\n"
                "    transport = 'TRXXXXXX'\n"
                "    lock_handle = client.lock_object(object_url, transport=transport)\n"
                "\n"
                "See references/WORKFLOWS.md -> Low-Level Pattern for the full correct template."
            )

        # Forget the PREVIOUS lock before attempting this one. These three are
        # written only by _verify_and_return_lock, which runs only on a 200 -- so
        # after a 409, a 403 or a lock that fails outright they still describe the
        # object locked before this one, and every caller that reads them is then
        # deciding about object B from object A's answer.
        #
        # push_object is the one that bites: its Bug 11 branch catches the 409,
        # reads a stale _last_lock_effective_transport, finds it differs from the
        # transport just requested, and RETRIES THE LOCK WITH AN UNRELATED
        # TRANSPORT -- swallowing the 409 message on the way. That message is the
        # one rewritten after it cost a consultant an afternoon on DS4, and this
        # is why nobody had seen it since. Cleared here rather than in each
        # caller, because the invariant belongs to the lock, not to the readers.
        self._last_lock_corrnr = None
        self._last_lock_is_link_up = None
        self._last_lock_effective_transport = None

        # Ensure we have CSRF token
        if not self.csrf_token:
            if self.debug_enabled:
                self._debug("[DEBUG] lock_object - fetching CSRF token")
            self.fetch_csrf_token()

        # Build lock request body (used for strategies 1-3)
        lock_body = f'''<?xml version="1.0" encoding="UTF-8"?>
<adtcore:objectReferences xmlns:adtcore="http://www.sap.com/adt/core">
  <adtcore:objectReference adtcore:uri="{object_url}" adtcore:name=""/>
</adtcore:objectReferences>'''

        # Define lock strategies to try in order
        # Format: (endpoint, use_query_param, description)
        lock_strategies = [
            ('/sap/bc/adt/locks', True, 'Standard REST lock endpoint'),
            ('/sap/bc/adt/core/objectlock', True, 'Core object lock endpoint'),
            (None, False, 'Object-specific lock via URL'),
        ]

        # What the object's own LOCK (the last strategy) came to, when it is neither a lock,
        # a 404 nor a plain refusal.
        last = None

        # Try each lock strategy
        for attempt_num, (endpoint, use_query_param, description) in enumerate(lock_strategies, 1):
            last = None
            if self.debug_enabled:
                self._debug(f"[DEBUG] lock_object attempt {attempt_num}/{len(lock_strategies)}: {description}")

            try:
                if endpoint:
                    # Strategy 1 & 2: REST endpoint based locking
                    headers = self._get_headers(
                        'application/vnd.sap.as+xml;charset=UTF-8;dataname=com.sap.adt.lock.result;q=0.8, application/vnd.sap.as+xml;charset=UTF-8;dataname=com.sap.adt.lock.result2;q=0.9',
                        'application/xml'
                    )
                    headers['X-sap-adt-sessiontype'] = 'stateful'

                    params = {}
                    if use_query_param:
                        params['_action'] = 'LOCK'
                        params['accessMode'] = access_mode
                        if transport:
                            params['corrNr'] = transport

                    response = self.session.post(
                        f"{self.url}{endpoint}",
                        headers=headers,
                        data=lock_body,
                        params=params,
                        timeout=self.timeout_short
                    )
                    self._update_cookies(response)
                else:
                    # Strategy 3: Object-specific lock via object URL with _action=LOCK
                    # This matches abap-adt-api pattern: POST to object URL with _action=LOCK
                    # NO body, just query parameters
                    headers = self._get_headers()
                    # Use the correct Accept header for lock response (abap-adt-api pattern)
                    headers['Accept'] = 'application/*,application/vnd.sap.as+xml;charset=UTF-8;dataname=com.sap.adt.lock.result'
                    headers['X-sap-adt-sessiontype'] = 'stateful'

                    lock_params = {'_action': 'LOCK', 'accessMode': access_mode}
                    if transport:
                        lock_params['corrNr'] = transport
                    response = self.session.post(
                        f"{self.url}{object_url}",
                        headers=headers,
                        params=lock_params,
                        timeout=self.timeout_short
                    )
                    self._update_cookies(response)

                if self.debug_enabled:
                    self._debug(f"[DEBUG] lock_object attempt {attempt_num} - status: {response.status_code}")

                # Success!
                if response.status_code == 200:
                    if self.debug_enabled:
                        self._debug(f"[DEBUG] lock_object - locked successfully with strategy {attempt_num}")

                    return self._verify_and_return_lock(response, object_url, transport, label=f'strategy {attempt_num}')

                # 404 - This endpoint doesn't exist, try next strategy
                elif response.status_code == 404:
                    if self.debug_enabled:
                        self._debug(f"[DEBUG] lock_object attempt {attempt_num} - endpoint not found (404), trying next strategy")
                    continue

                # 403 - CSRF token might be expired, refresh and retry this strategy once
                elif response.status_code == 403 and 'CSRF' in response.text:
                    if self.debug_enabled:
                        self._debug(f"[DEBUG] lock_object attempt {attempt_num} - CSRF error, refreshing token and retrying")
                    try:
                        # Bug 18a: force-refresh the token (bypasses the disk cache
                        # which can hold a stale-but-in-TTL token). Also update the
                        # `headers` dict that was built before the fetch since it
                        # still carries the old `X-CSRF-Token`.
                        self.fetch_csrf_token(force_refresh=True)
                        headers['X-CSRF-Token'] = self.csrf_token

                        # Retry the same strategy with fresh token
                        if endpoint:
                            retry_params = {'_action': 'LOCK', 'accessMode': access_mode}
                            if transport:
                                retry_params['corrNr'] = transport
                            response = self.session.post(
                                f"{self.url}{endpoint}",
                                headers=headers,
                                data=lock_body,
                                params=retry_params,
                                timeout=self.timeout_short
                            )
                            self._update_cookies(response)
                        else:
                            # Strategy 3: object-specific lock (no body) — rebuild headers
                            # so they pick up the freshly fetched token via _get_headers()
                            headers = self._get_headers()
                            headers['Accept'] = 'application/*,application/vnd.sap.as+xml;charset=UTF-8;dataname=com.sap.adt.lock.result'
                            headers['X-sap-adt-sessiontype'] = 'stateful'
                            retry_params = {'_action': 'LOCK', 'accessMode': access_mode}
                            if transport:
                                retry_params['corrNr'] = transport
                            response = self.session.post(
                                f"{self.url}{object_url}",
                                headers=headers,
                                params=retry_params,
                                timeout=self.timeout_short
                            )
                            self._update_cookies(response)

                        # Check if retry succeeded
                        if response.status_code == 200:
                            if self.debug_enabled:
                                self._debug(f"[DEBUG] lock_object - locked successfully after CSRF refresh with strategy {attempt_num}")

                            return self._verify_and_return_lock(response, object_url, transport, label=f'strategy {attempt_num} after CSRF refresh')
                        else:
                            if self.debug_enabled:
                                self._debug(f"[DEBUG] lock_object attempt {attempt_num} - retry after CSRF refresh failed with status {response.status_code}")
                            last = response
                            continue
                    except SAPLockError:
                        raise
                    except Exception as retry_ex:
                        last = retry_ex
                        if self.debug_enabled:
                            self._debug(f"[DEBUG] lock_object attempt {attempt_num} - CSRF refresh retry failed: {str(retry_ex)[:50]}")
                        continue

                # Handle 403 errors - could be lock conflict or stale lock from same user
                elif response.status_code == 403:
                    response_text = response.text if response.text else ''

                    # Try to extract lock owner from the 403 response
                    # SAP returns: <message>User X is already editing object Y</message>
                    # Also check T100KEY-V1 for the user
            
                    # SAP's message key first: it is the same in every logon language, while
                    # the wordings below missed a Turkish or changed sentence and the source
                    # was then written without a lock (2026-12-22).
                    lock_owner = parse_enqueue_owner(response_text)
                    current_user = self.user.upper() if hasattr(self, 'user') and self.user else ''

                    # Try multiple patterns to find the lock owner
                    # "is currently editing" is what NS4 answers (2026-10-19), and it was
                    # not matched: the owner stayed unknown, the 403 was taken for an
                    # authorization problem, every strategy fell through to
                    # 'NO_LOCK_SUPPORT' and the push WROTE THE SOURCE without a lock --
                    # while another session held it, whoever that session belonged to.
                    owner_patterns = [
                        r'<T100KEY-V1>\s*([A-Z0-9_]+)\s*</T100KEY-V1>',
                        r'user\s+([A-Z0-9_]+)\s+is\s+(?:already|currently)\s+editing',
                        r'kullanıcı\s+([A-Z0-9_]+)\s+zaten',
                        r'benutzer\s+([A-Z0-9_]+)\s+bearbeitet',
                        r'utilisateur\s+([A-Z0-9_]+)\s+modifie',
                    ]

                    for pattern in ([] if lock_owner else owner_patterns):
                        match = re.search(pattern, response_text, re.IGNORECASE)
                        if match:
                            lock_owner = match.group(1).upper()
                            break

                    if self.debug_enabled:
                        self._debug(f"[DEBUG] lock_object attempt {attempt_num} - 403 detected, lock_owner={lock_owner}, current_user={current_user}")

                    # Check if the lock is held by the SAME user (stale lock from previous session)
                    if lock_owner and lock_owner == current_user:
                        if self.debug_enabled:
                            self._debug("[DEBUG] lock_object - Same user has stale lock")

                        # Try to recover from stale lock
                        try:
                            # Try object-specific unlock
                            unlock_headers = self._get_headers()
                            unlock_headers['Accept'] = 'application/xml'
                            unlock_headers['X-sap-adt-sessiontype'] = 'stateful'

                            unlock_resp = self.session.post(
                                f"{self.url}{object_url}",
                                headers=unlock_headers,
                                params={'_action': 'UNLOCK', 'accessMode': access_mode},
                                timeout=self.timeout_short
                            )
                            self._update_cookies(unlock_resp)

                            if self.debug_enabled:
                                self._debug(f"[DEBUG] lock_object - Unlock response: {unlock_resp.status_code}")

                            # Add a small delay to allow SAP to process the unlock
                        
                            time.sleep(0.5)

                            # Try lock again after unlock
                            self.fetch_csrf_token()
                            headers = self._get_headers()
                            headers['Accept'] = 'application/*,application/vnd.sap.as+xml;charset=UTF-8;dataname=com.sap.adt.lock.result'
                            headers['X-sap-adt-sessiontype'] = 'stateful'

                            relock_params = {'_action': 'LOCK', 'accessMode': access_mode}
                            if transport:
                                relock_params['corrNr'] = transport
                            response = self.session.post(
                                f"{self.url}{object_url}",
                                headers=headers,
                                params=relock_params,
                                timeout=self.timeout_short
                            )
                            self._update_cookies(response)

                            if response.status_code == 200:
                                if self.debug_enabled:
                                    self._debug(f"[DEBUG] lock_object - Successfully recovered from stale lock")
                                return self._verify_and_return_lock(response, object_url, transport, label='after stale lock recovery')

                        except SAPLockError:
                            raise   # locked, but under another request: not "your own user"
                        except Exception as unlock_ex:
                            if self.debug_enabled:
                                self._debug(f"[DEBUG] lock_object - Unlock/retry failed: {str(unlock_ex)[:50]}")

                        # 2026-10-17 FIX (a consultant's), confirmed on NS4 2026-10-19: with a
                        # second session of the same user holding the program, the old
                        # 'NO_LOCK_SUPPORT' answer let the PUT run -- the source WAS written
                        # (inactive) under the other session's editor, and only the activation
                        # then failed on the lock. Stopping here writes nothing.
                        # Originally: this used to return 'NO_LOCK_SUPPORT' here and let
                        # the caller's PUT "try anyway" -- which is actively WRONG information
                        # in this branch specifically. We only reach this branch after SAP
                        # answered a REAL 403 naming OUR OWN user as the lock holder, so the
                        # explicit lock endpoint demonstrably EXISTS and DOES enforce locks on
                        # this object -- 'NO_LOCK_SUPPORT' (which elsewhere legitimately means
                        # "no lock endpoint / old system, proceed unlocked") is the one
                        # conclusion already ruled out by the evidence in hand. Proceeding to
                        # PUT after this silently either (a) fails with the identical 403, or
                        # (b) succeeds by coincidence while leaving the real holder's lock
                        # intact -- neither tells the caller what is actually going on.
                        #
                        # Root cause this self-recovery cannot fix, confirmed live (RISE DEV,
                        # 17.10.2026): `object_url` here is whatever URL THIS call was asked to
                        # lock. For a sub-resource that shares its PARENT's kernel enqueue key
                        # -- confirmed for program text-elements
                        # (`/sap/bc/adt/textelements/programs/<name>` enqueues under the SAME
                        # argument as the program's own
                        # `/sap/bc/adt/programs/programs/<name>`) -- the 403 can name the
                        # object while this unlock/relock cycle, scoped to the sub-resource URL
                        # alone, never touches the actual holder of that shared enqueue. The
                        # same self-cycle "succeeding" (reaching `response.status_code == 200`
                        # above) does NOT happen in that case — if it had, we would already
                        # have returned; reaching this point means the retry itself also still
                        # failed, which is the one honest signal available: whatever holds this
                        # lock was not released by anything this process can do.
                        #
                        # NOT the same bug class for message classes (MSAG): a message class
                        # and its message texts are ONE ADT resource/URL
                        # (`/sap/bc/adt/messageclass/<name>`, see `_msag_url`) — there is no
                        # separate "editing the class" vs "editing its texts" lock target to
                        # collide, so this specific parent/child mismatch does not apply there.
                        if self.debug_enabled:
                            self._debug("[DEBUG] lock_object - stale same-user lock self-recovery "
                                       "exhausted; raising (was: silently returning NO_LOCK_SUPPORT)")
                        raise SAPLockError(
                            f"Object is locked by your OWN user ('{current_user}'), and this "
                            f"tool's own unlock->relock self-recovery just ran and still could "
                            f"not clear it. This happens either because a DIFFERENT, LIVE "
                            f"session under the same account (most often a SAP GUI window in "
                            f"SE38/SE80/SE24/SE11 change mode, not Display) is holding it, OR "
                            f"-- if this URL is a sub-resource such as program text-elements -- "
                            f"because the real lock is held on the PARENT object, which shares "
                            f"the same kernel enqueue argument but was never touched by this "
                            f"call. No further automated retry here will change the outcome.\n"
                            f"FIRST, check for an open GUI/editor window on this object under "
                            f"'{current_user}' and close it (or switch to Display) -- the fast, "
                            f"usually correct fix.\n"
                            f"If none is open: SM12, filter by USER = {current_user} ONLY (not "
                            f"by object name -- the enqueue argument often will not match a "
                            f"plain text search on the name), find the matching entry by eye, "
                            f"and delete it.\n"
                            f"Object: {unquote(object_url.split('/')[-1])}",
                            lock_owner=current_user,
                            status_code=403,
                            response_text=response_text[:500]
                        )

                    # If DIFFERENT user has the lock, raise exception
                    if lock_owner:
                        raise SAPLockError(
                            f"Object is locked by user '{lock_owner}'.\n\n"
                            f"Options:\n"
                            f"  1. Wait for them to finish editing\n"
                            f"  2. Ask {lock_owner} to close their SAP session\n"
                            f"  3. Use SM12 to release lock 'EADT_LOCK' (if you have authorization)\n\n"
                            f"Object: {unquote(object_url.split('/')[-1])}",
                            lock_owner=lock_owner,
                            status_code=403,
                            response_text=response_text[:500]
                        )

                    # Other 403 - authorization issue, try next strategy
                    if self.debug_enabled:
                        self._debug(f"[DEBUG] lock_object attempt {attempt_num} - 403 authorization issue, trying next strategy")
                    continue

                # 409 - Transport conflict: object locked under a different transport
                elif response.status_code == 409:
                    response_text = response.text if response.text else ''
                    raise SAPLockError(
                        self._transport_conflict_message(object_url, transport, response_text),
                        status_code=409, response_text=response_text[:500])

                # Other errors - try next strategy
                else:
                    if self.debug_enabled:
                        self._debug(f"[DEBUG] lock_object attempt {attempt_num} - failed with status {response.status_code}")
                    # Try next strategy
                    last = response
                    continue

            except SAPLockError:
                raise
            except Exception as e:
                if self.debug_enabled:
                    self._debug(f"[DEBUG] lock_object attempt {attempt_num} - exception: {str(e)[:100]}")
                # Check if this is our custom lock conflict exception
                if 'locked by user' in str(e):
                    raise  # Re-raise lock conflict exceptions
                # Try next strategy
                last = e
                continue

        # All REST-based lock strategies failed
        # Only return NO_LOCK_SUPPORT if we got 404 (endpoint not found)
        # If we got other errors, the lock endpoint exists but has issues
        if self.debug_enabled:
            self._debug("[DEBUG] lock_object - All REST lock strategies failed")

        # A timeout or a 5xx says nothing about lock support, and somebody may hold the object:
        # stop here instead of letting the caller write without a lock (2026-12-22). RetryError
        # is the session's own word for a 502/503/504 that stayed.
        locked_name = unquote(object_url.split('/')[-1])
        # A 501 does say it: this object type has no lock.
        if (getattr(last, 'status_code', None) or 0) >= 500 and last.status_code != 501:
            raise SAPADTError(
                f"SAP could not lock {locked_name}: the LOCK request ended with HTTP "
                f"{last.status_code}. Nothing was written.",
                status_code=last.status_code, response_text=last.text)
        if isinstance(last, Exception) and isinstance(
                last, (requests.exceptions.Timeout, requests.exceptions.RetryError)):
            raise SAPConnectionError(
                f"SAP did not answer the LOCK request for {locked_name} in time. Nothing was "
                f"written. Try again; if SAP then says you are editing it yourself, the lock was "
                f"taken after all (adt_clear_lock). {last}")

        # Return placeholder - operations will proceed without explicit locking.
        # CAUTION (interpretation): reaching here means EITHER the lock endpoint 404'd
        # (genuine "no lock endpoint" / old system) OR every strategy hit a non-404 error
        # (403 authorization, malformed response, broken stateful session, ...). The bare
        # 'NO_LOCK_SUPPORT' string cannot tell these apart, so callers/agents must NOT read
        # it as proof that Basis disabled ADT writes. Verify via an MCP atomic push (one
        # persistent stateful session) before concluding system-policy — a per-process CLI
        # fallback loses the stateful session and produces this exact false signal.
        if self.debug_enabled:
            self._debug("[DEBUG] lock_object - NO_LOCK_SUPPORT cause=all_strategies_failed (404 or non-404 errors; NOT a system-policy verdict)")
        return 'NO_LOCK_SUPPORT'

    def unlock_object(self, object_url, lock_handle):
        """
        Unlock an ABAP object with fallback strategies.

        Updated to match abap-adt-api pattern: POST to object URL with _action=UNLOCK
        and URL-encoded lockHandle parameter.

        Args:
            object_url: URL of the object to unlock
            lock_handle: Lock handle from lock_object()

        Returns:
            True if unlocked successfully (HTTP 200/204) or no lock was held.
            False if a real lock handle was supplied but every unlock strategy
            failed — the lock likely leaked. Callers MUST treat False as a
            possible stale lock (re-pushing on top of it can spawn a ghost
            transport) and surface it rather than silently continuing.
        """
        # Skip if locks not supported on this system or implicit lock
        if lock_handle in ['NO_LOCK_SUPPORT', 'IMPLICIT_LOCK', None, '']:
            if self.debug_enabled:
                self._debug(f"[DEBUG] unlock_object - skipping unlock for lock_handle: {lock_handle}")
            return True

        # Strategy 1: Try object-specific unlock (abap-adt-api pattern)
        # POST to object URL with _action=UNLOCK and URL-encoded lockHandle
        if self.debug_enabled:
            self._debug(f"[DEBUG] unlock_object - trying object-specific unlock (abap-adt-api pattern)")

        try:
            from urllib.parse import quote

            headers = self._get_headers()
            headers['X-sap-adt-sessiontype'] = 'stateful'

            # URL-encode the lock handle (abap-adt-api pattern)
            response = self.session.post(
                f"{self.url}{object_url}",
                headers=headers,
                params={'_action': 'UNLOCK', 'lockHandle': quote(lock_handle)},
                timeout=self.timeout_short
            )
            self._update_cookies(response)

            if response.status_code in [200, 204]:
                if self.debug_enabled:
                    self._debug(f"[DEBUG] unlock_object - unlocked successfully via object-specific unlock")
                return True
            else:
                if self.debug_enabled:
                    self._debug(f"[DEBUG] unlock_object - object-specific unlock failed: {response.status_code}")
        except Exception as e:
            if self.debug_enabled:
                self._debug(f"[DEBUG] unlock_object - object-specific unlock exception: {str(e)[:100]}")

        # Strategy 2 & 3: Fallback to REST endpoints (legacy)
        unlock_strategies = [
            ('/sap/bc/adt/locks', 'Standard REST lock endpoint'),
            ('/sap/bc/adt/core/objectlock', 'Core object lock endpoint'),
        ]

        for endpoint, description in unlock_strategies:
            if self.debug_enabled:
                self._debug(f"[DEBUG] unlock_object - trying: {description}")

            try:
                headers = self._get_headers()

                response = self.session.delete(
                    f"{self.url}{endpoint}",
                    headers=headers,
                    params={'_action': 'UNLOCK', 'lockHandle': lock_handle},
                    timeout=self.timeout_short
                )
                self._update_cookies(response)

                if response.status_code in [200, 204]:
                    if self.debug_enabled:
                        self._debug(f"[DEBUG] unlock_object - unlocked successfully via {description}")
                    return True
                elif response.status_code == 404:
                    # This endpoint doesn't exist, try next strategy
                    if self.debug_enabled:
                        self._debug(f"[DEBUG] unlock_object - {description} not found (404)")
                    continue
                else:
                    # Try next strategy for other errors
                    if self.debug_enabled:
                        self._debug(f"[DEBUG] unlock_object - {description} failed: {response.status_code}")
                    continue

            except Exception as e:
                if self.debug_enabled:
                    self._debug(f"[DEBUG] unlock_object - {description} exception: {str(e)[:100]}")
                continue

        # All unlock attempts failed. Do NOT raise (locks time out on their own),
        # but report failure honestly so the caller knows the lock may still be
        # held. Returning True here was a latent bug: it made push_object believe
        # the lock was released, so its retry loop never ran and a leaked lock was
        # reported as lock_released=True. A stale lock then drives the next push
        # into the 409 / stale-lock path that spawns ghost transports.
        if self.debug_enabled:
            self._debug("[DEBUG] unlock_object - all strategies failed; lock may persist until SAP timeout")
        return False

    def is_object_locked(self, object_url, probe=True):
        """Is the object held in an ENQUEUE lock? {locked, lock_owner, lock_handle, method}.

        Until 2026-11-12 this asked GET /sap/bc/adt/locks, which does not exist (NS4
        answers 404 "Resource /sap/bc/adt/locks does not exist"), and read the 404 as
        "not locked" -- so every caller was told "free" about a locked object. It now
        asks the only way ADT answers: a LOCK. Success means the object was free (the
        lock is released at once); HTTP 403 with message EU510 means someone holds it,
        and V1 names who (language-independent). probe=False skips the LOCK and returns
        None ("unknown") -- for callers that are about to lock anyway.
        Returns None when the answer is neither.
        """
        if not probe:
            return None
        try:
            headers = self._get_headers(
                'application/vnd.sap.as+xml;charset=UTF-8;dataname=com.sap.adt.lock.result;q=0.8, '
                'application/vnd.sap.as+xml;charset=UTF-8;dataname=com.sap.adt.lock.result2;q=0.9')
            headers['X-sap-adt-sessiontype'] = 'stateful'
            response = self._request_with_csrf_retry(
                'post', f"{self.url}{object_url}", headers=headers,
                params={'_action': 'LOCK', 'accessMode': 'MODIFY'}, timeout=self.timeout_short)
            return self._lock_probe_result(response, object_url)
        except Exception:  # audit: empty-ok None = unknown; adt_clear_lock reports it as unknown
            return None

    def _lock_probe_result(self, response, object_url):
        text = response.text or ''
        if response.status_code == 200:
            m = re.search(r'<LOCK_HANDLE>([^<]+)</', text)
            if m:
                try:
                    self.unlock_object(object_url, m.group(1))
                except Exception:
                    pass
            return {'locked': False, 'lock_owner': None, 'lock_handle': None, 'method': 'probe'}
        owner = parse_enqueue_owner(text)
        if response.status_code == 403 and owner is not None:
            return {'locked': True, 'lock_owner': owner, 'lock_handle': None, 'method': 'probe'}
        return None

    def lock_object_with_retry(self, object_url, access_mode='MODIFY', transport=None, max_retries=3, retry_delay=2, allow_no_transport=False):
        """
        Lock an object with retry logic for transient failures.

        Args:
            object_url: URL of the object to lock
            access_mode: 'MODIFY' or 'READ'
            transport: Transport request number (corrNr). Always pass this to prevent
                       SAP CTS from auto-creating a ghost transport during lock.
            max_retries: Maximum number of retry attempts
            retry_delay: Seconds to wait between retries

        Returns:
            lock_handle if successful

        Raises:
            Exception with details if lock fails after all retries
        """
    

        last_error = None
        for attempt in range(max_retries):
            try:
                return self.lock_object(object_url, access_mode, transport=transport, allow_no_transport=allow_no_transport)
            except Exception as e:
                last_error = e
                error_text = str(e)

                # Check for stale lock (403 or specific error messages)
                if '403' in error_text or 'locked by' in error_text.lower() or 'stale' in error_text.lower():
                    # Check who has the lock
                    lock_info = self.is_object_locked(object_url)
                    # Since 2026-11-12 this really sees the lock. Stop only for ANOTHER
                    # user's lock; our own (another session) keeps the old retry path.
                    if (lock_info and lock_info.get('locked')
                            and (lock_info.get('lock_owner') or '').upper()
                            not in ((self.user or '').upper(), 'UNKNOWN')):
                        raise SAPLockError(
                            f"Object is locked by user '{lock_info.get('lock_owner', 'unknown')}'. "
                            f"Please unlock it manually or wait for the lock to expire.",
                            lock_owner=lock_info.get('lock_owner')
                        )

                # Retry for transient errors
                if attempt < max_retries - 1:
                    time.sleep(retry_delay)
                    # Refresh CSRF token before retry
                    self.fetch_csrf_token()

        raise SAPLockError(f"Failed to lock object after {max_retries} attempts: {last_error}")

    def safe_unlock(self, object_url, lock_handle):
        """
        Safely unlock an object, ignoring errors.

        Use this in finally blocks to ensure cleanup.

        Returns:
            True if unlocked successfully, False otherwise
        """
        if not lock_handle:
            return True
        try:
            # Honor unlock_object's boolean: it returns False when every unlock
            # strategy failed (a leaked lock), not just on exception. Returning
            # True here regardless would let a leaked lock be reported as released.
            return bool(self.unlock_object(object_url, lock_handle))
        except Exception:
            return False

    def object_lock(self, object_url, access_mode='MODIFY'):
        """
        Context manager for safe object locking.

        Usage:
            with client.object_lock('/sap/bc/adt/oo/classes/zcl_test') as lock_handle:
                # Do modifications
                client.update_source(...)
            # Object is automatically unlocked

        Returns:
            Context manager that yields the lock_handle
        """
        from contextlib import contextmanager

        @contextmanager
        def lock_context():
            lock_handle = None
            try:
                lock_handle = self.lock_object_with_retry(object_url, access_mode)
                yield lock_handle
            finally:
                self.safe_unlock(object_url, lock_handle)

        return lock_context()

    def check_run(self, object_url, version='inactive', content=None, context=None):
        """Read-only syntax check: POST /sap/bc/adt/checkruns?reporters=abapCheckRun.

        Never goes to the activation endpoint (no lock, transport, activation or source write).
        Default `inactive` checks the pending version; an object with none comes back
        'not_measured' (status notProcessed) -- the caller decides whether to ask for `active`.
        Returns the `parse_checkrun` dict plus `http_status`; a network error or a non-200
        answer is 'not_measured', never an exception and never 'clean'.
        """
        if version not in ('inactive', 'active'):
            raise ValueError("check_run version must be 'inactive' or 'active', got %r" % (version,))
        headers = self._get_headers('application/vnd.sap.adt.checkmessages+xml',
                                    'application/*' if content is not None
                                    else 'application/vnd.sap.adt.checkobjects+xml')
        try:
            r = self._request_with_csrf_retry(
                'post', f"{self.url}{CHECKRUN_PATH}", headers=headers,
                data=checkrun_body(object_url, version, content, context).encode('utf-8'),
                params={'reporters': CHECKRUN_REPORTER})
        except Exception as exc:  # noqa: BLE001 -- not measured, not clean
            res = parse_checkrun('', object_url, version)
            res['reason'] = 'exception:%s' % type(exc).__name__
            res['http_status'] = None
            return res
        code = getattr(r, 'status_code', None)
        if code != 200:
            res = parse_checkrun('', object_url, version)
            res['reason'] = 'http_%s' % code
            res['http_status'] = code
            return res
        res = parse_checkrun(r.text, object_url, version)
        res['http_status'] = code
        return res

    def syntax_check_via_activation(self, object_name, object_url):
        """LEGACY, NOT read-only: posts to the activation endpoint with preauditRequested=true,
        which SAP ignores -- a clean pending inactive version gets ACTIVATED (measured on NS4,
        2026-10-27). Kept only for callers that activate anyway; the syntax check tools use
        check_run(). Check syntax using the ADT activation endpoint in pre-audit mode.

        This performs a syntax check without actually activating the object.

        Returns:
            dict with 'valid' (bool), 'errors' (list), 'warnings' (list)

        Note:
            Uses the activation endpoint with pre-audit mode which checks
            syntax but does not activate. The response format is the same
            as activate_object() but activationExecuted will be false.
        """
        # Determine object type from URL
        object_type = self._extract_object_type(object_url)
        parent_uri = self._extract_parent_uri(object_url)

        # Build activation request for pre-audit (syntax check only)
        activation_body = f'''<?xml version="1.0" encoding="UTF-8"?>
<adtcore:objectReferences xmlns:adtcore="http://www.sap.com/adt/core">
  <adtcore:objectReference adtcore:uri="{object_url}" adtcore:type="{object_type}" adtcore:name="{object_name}" adtcore:parentUri="{parent_uri}"/>
</adtcore:objectReferences>'''

        headers = self._get_headers(
            'application/xml',
            'application/vnd.sap.adt.objectactivation.result.v1+xml'
        )

        # Use preaudit mode - checks syntax but does NOT activate
        response = self._request_with_csrf_retry(
            'post', f"{self.url}/sap/bc/adt/activation",
            headers=headers,
            data=activation_body,
            params={'method': 'activate', 'preauditRequested': 'true'},
        )

        if response.status_code == 403:
            # Object is locked - parse lock owner for actionable error
            lock_user = 'another user'
            try:
                user_match = re.search(r'<entry key="T100KEY-V1">([^<]+)</entry>', response.text)
                if not user_match:
                    user_match = re.search(r"<entry key='T100KEY-V1'>([^<]+)</entry>", response.text)
                if user_match:
                    lock_user = user_match.group(1).strip()
            except Exception:
                pass
            return {
                'valid': False,
                'errors': [{'message': f'Object locked by {lock_user}. Release lock in SM12 or close other sessions.'}],
                'warnings': [],
                'locked': True,
                'lock_user': lock_user,
                'activation_executed': False,
                'check_executed': False
            }

        if response.status_code != 200:
            raise SAPADTError(
                f"Syntax check failed: HTTP {response.status_code}",
                status_code=response.status_code,
                response_text=response.text[:4000]
            )

        # Handle empty response (some SAP configurations return empty for pure pre-audit)
        if not response.text or len(response.text.strip()) < 50:
            return {
                'valid': True,  # Assume valid if no errors returned
                'errors': [],
                'warnings': [],
                'activation_executed': False,
                'check_executed': True
            }

        # Parse the XML response (same format as activate_object)


        result = {
            'valid': False,
            'activation_executed': False,
            'check_executed': False,
            'generation_executed': False,
            'errors': [],
            'warnings': []
        }

        try:
            root = ET.fromstring(response.text)

            # Namespace for checklist
            ns_chkl = {'chkl': 'http://www.sap.com/abapxml/checklist'}

            # Check properties
            props = root.find('.//chkl:properties', ns_chkl)
            if props is not None:
                result['activation_executed'] = props.get('activationExecuted', 'false') == 'true'
                result['check_executed'] = props.get('checkExecuted', 'false') == 'true'
                result['generation_executed'] = props.get('generationExecuted', 'false') == 'true'

            # Collect messages (errors and warnings)
            for elem in root.iter():
                tag_name = elem.tag.split('}')[-1] if '}' in elem.tag else elem.tag

                if tag_name == 'msg':
                    msg_type = elem.get('type', 'W')
                    obj_descr = elem.get('objDescr', '')
                    line = elem.get('line', '0')
                    href = elem.get('href', '')

                    text = ''
                    for child in elem.iter():
                        child_tag = child.tag.split('}')[-1] if '}' in child.tag else child.tag
                        if child_tag == 'txt' and child.text:
                            text = child.text
                            break

                    message_info = {
                        'type': msg_type,
                        'message': text,
                        'object': obj_descr,
                        'line': line,
                        'href': href
                    }

                    if msg_type in ('E', 'A', 'X'):
                        result['errors'].append(message_info)
                    elif msg_type == 'W':
                        result['warnings'].append(message_info)

            # Valid if:
            # 1. checkExecuted=true and no errors → SAP ran the check, it passed
            # 2. No errors and SAP skipped check (already clean / generation only) → valid
            # 3. Errors present → always invalid
            if result['errors']:
                result['valid'] = False
            elif result['check_executed']:
                result['valid'] = True
            elif not result['errors']:
                # SAP skipped the check (object already clean or only generation ran)
                result['valid'] = True
            else:
                result['valid'] = False

        except ET.ParseError as e:
            result['valid'] = False
            result['errors'] = [{'message': f'Could not parse syntax check response: {e}'}]

        return result

    def clear_enqueue_lock(self, object_url, transport=None):
        """Clear a stale SAP enqueue lock by acquiring and releasing it.

        When the same user holds a leftover enqueue lock from a previous session,
        this performs a lock→unlock cycle to clear it.

        WHAT THIS CANNOT DO (2026-10-17, found live): classic SAP enqueue is
        cumulative per user+argument. If the SAME user is holding the object open
        in a DIFFERENT, STILL-LIVE session (a SAP GUI editor window in change mode
        is the common real case, not a dead/leaked session), this method's own
        lock→unlock cycle acquires and releases ITS OWN reference and returns True
        — a real, honest success — while the OTHER session's hold is completely
        untouched. A caller that sees True here and assumes the ORIGINAL 403 is now
        gone is assuming something this method never checked. There is no API call
        available to this client that can verify or force-release someone else's
        live lock; only SM12 (filtered by USER, not by object name — the enqueue
        argument frequently does not match a plain text search) or closing the
        other session actually does that.

        Args:
            object_url: URL of the object whose enqueue lock should be cleared
            transport: Optional transport corrNr. Pass this when known to avoid
                       SAP CTS auto-creating a ghost transport during the lock step.

        Returns:
            True if THIS cycle's own lock→unlock succeeded — NOT proof that a
            pre-existing lock from elsewhere was released. False if even this
            cycle failed outright (e.g. SAP refused even this user's own second
            concurrent lock attempt).
        """
        if self.debug_enabled:
            self._debug(f"[DEBUG] clear_enqueue_lock - attempting lock→unlock cycle for {object_url}")

        try:
            # allow_no_transport=True: this is a cleanup-only lock→unlock, no write follows,
            # so no CTS entry is triggered even without corrNr.
            lock_handle = self.lock_object(object_url, transport=transport, allow_no_transport=True)
            if lock_handle and lock_handle not in ['NO_LOCK_SUPPORT', 'IMPLICIT_LOCK']:
                # Honor the unlock result: if the release leg of the cycle failed,
                # the lock was NOT actually cleared — report False, do not claim success.
                unlocked = bool(self.unlock_object(object_url, lock_handle))
                if self.debug_enabled:
                    self._debug(f"[DEBUG] clear_enqueue_lock - lock->unlock cycle {'succeeded' if unlocked else 'FAILED on release'}")
                return unlocked
            elif lock_handle in ['NO_LOCK_SUPPORT', 'IMPLICIT_LOCK']:
                # Lock endpoint doesn't support explicit locks, nothing to clear
                if self.debug_enabled:
                    self._debug(f"[DEBUG] clear_enqueue_lock - no explicit lock to clear ({lock_handle})")
                return True
        except Exception as e:
            if self.debug_enabled:
                self._debug(f"[DEBUG] clear_enqueue_lock - failed: {str(e)[:150]}")
            return False

        return False

    def find_ghost_transports(self, user=None, days=1):
        """The user's open requests SAP created by itself (ghost_title.py), dated today or
        up to `days` before; [] when none or when unreadable.

        Asked after a lock failed with 409, so the user knows what to look at in SE10. The
        window is days, not seconds: E070 carries the SERVER's clock, and a PC an hour off
        would never find the request it caused.
        """
        from datetime import date, timedelta

        from ghost_title import is_ghost_title

        since = (date.today() - timedelta(days=days)).strftime('%Y%m%d')
        target_user = (user or self.user).upper().replace("'", "''")
        try:
            # The text is in E07T, one row per language. Compared here and not in the
            # WHERE: SAP writes it in the logon language, and SQL compares upper/lower case.
            rows = self._table_rows(
                "SELECT r~trkorr, t~as4text FROM e070 AS r INNER JOIN e07t AS t ON t~trkorr = r~trkorr\n"
                f"WHERE r~as4user = '{target_user}' AND r~trstatus = 'D' AND r~trfunction = 'K'\n"
                f"AND r~as4date >= '{since}'", 500)
        except Exception:  # audit: empty-ok advisory only: a missed warning after a 409, no decision rests on it
            return []
        return list(dict.fromkeys(r['TRKORR'] for r in rows
                                  if r.get('TRKORR') and is_ghost_title(r.get('AS4TEXT'))))

    def _parse_activation_response(self, response, object_name):
        """Parse a chkl: or ioc: activation response and return a result dict.

        Handles three response shapes (Bug 13/15 fix):
          1. Empty body (len < 50)  → immediate success
          2. <ioc:inactiveObjects>  → SAP refused; returns list of refs that must be activated
          3. <chkl:messages>        → normal check result; parse activationExecuted / errors

        Returns dict with keys:
          success (bool), activation_executed (bool), check_executed (bool),
          generation_executed (bool), errors (list), warnings (list),
          response (str), ioc_refs (list of (uri, type, name) tuples)
        """
        IOC_NS = 'http://www.sap.com/abapxml/inactiveCtsObjects'
        ADT_CORE_NS = 'http://www.sap.com/adt/core'

        result = {
            'success': False,
            'activation_executed': False,
            'check_executed': False,
            'generation_executed': False,
            'errors': [],
            'warnings': [],
            'response': response.text,
            'ioc_refs': [],
        }

        text = response.text or ''

        # Shape 1: empty body = SAP activated with no messages
        if not text or len(text.strip()) < 50:
            result['success'] = True
            result['activation_executed'] = True
            return result

        # Shape 2: ioc:inactiveObjects — SAP rejected single-object activation,
        # returns list of all sub-objects that must be activated together (Bug 13/15)
        if 'inactiveObjects' in text or f'{{{IOC_NS}}}' in text or 'ioc:inactiveObjects' in text:
            try:
                root = ET.fromstring(text)
                refs = []
                for entry in root.iter(f'{{{IOC_NS}}}entry'):
                    ref = entry.find(f'{{{IOC_NS}}}object/{{{IOC_NS}}}ref')
                    if ref is None:
                        ref = entry.find(f'{{{IOC_NS}}}ref')
                    if ref is not None:
                        uri = ref.get(f'{{{ADT_CORE_NS}}}uri') or ref.get('uri', '')
                        atype = ref.get(f'{{{ADT_CORE_NS}}}type') or ref.get('type', '')
                        name = ref.get(f'{{{ADT_CORE_NS}}}name') or ref.get('name', object_name)
                        if atype and '/RQ' not in atype:
                            refs.append((uri, atype, name))
                result['ioc_refs'] = refs
            except ET.ParseError:  # audit: empty-ok success stays False unless a shape proves it
                pass
            return result

        # Shape 3: chkl:messages
        try:
            root = ET.fromstring(text)
            ns_chkl = {'chkl': 'http://www.sap.com/abapxml/checklist'}

            props = root.find('.//chkl:properties', ns_chkl)
            if props is not None:
                result['activation_executed'] = props.get('activationExecuted', 'false') == 'true'
                result['check_executed'] = props.get('checkExecuted', 'false') == 'true'
                result['generation_executed'] = props.get('generationExecuted', 'false') == 'true'

            for elem in root.iter():
                tag_name = elem.tag.split('}')[-1] if '}' in elem.tag else elem.tag
                if tag_name == 'msg':
                    msg_type = elem.get('type', 'W')
                    obj_descr = elem.get('objDescr', '')
                    line = elem.get('line', '0')
                    href = elem.get('href', '')
                    msg_text = ''
                    for child in elem.iter():
                        child_tag = child.tag.split('}')[-1] if '}' in child.tag else child.tag
                        if child_tag == 'txt' and child.text:
                            msg_text = child.text
                            break
                    message_info = {'type': msg_type, 'message': msg_text,
                                    'object': obj_descr, 'line': line, 'href': href}
                    # A (abort) and X (exit) are worse than E, not something to skip: a
                    # response with activationExecuted="true" can still carry them, and
                    # counting only E reported that as a clean activation.
                    if msg_type in ('E', 'A', 'X'):
                        result['errors'].append(message_info)
                    elif msg_type == 'W':
                        result['warnings'].append(message_info)

            if result['errors']:
                result['success'] = False
            elif result['activation_executed']:
                result['success'] = True
            elif result['generation_executed']:
                result['success'] = True
            else:
                result['success'] = False
                result['errors'].append({
                    'type': 'W',
                    'message': 'SAP returned activationExecuted=false with no errors and no generation. '
                               'Object may be inactive. Please verify in SE24 or activate manually.',
                    'object': object_name, 'line': '0', 'href': ''
                })

        except ET.ParseError as e:
            has_error = re.search(r'type="[EAX]"', text) is not None
            if 'activationExecuted="true"' in text and not has_error:
                result['success'] = True
                result['activation_executed'] = True
            elif has_error:
                result['errors'] = [{'message': 'SAP reported an error in an activation response '
                                                'that could not be parsed; treat as not activated.',
                                     'type': 'E', 'object': object_name, 'line': '0', 'href': ''}]
            elif 'generationExecuted="true"' in text:
                result['success'] = True
                result['generation_executed'] = True
            else:
                result['errors'] = [{'message': f'Could not parse activation response: {e}',
                                     'type': 'E', 'object': object_name, 'line': '0', 'href': ''}]

        return result

    def activate_object(self, object_name, object_url):
        """Activate an ABAP object using two-phase pre-audit + batch activation.

        Phase 1 (pre-audit): POST with preauditRequested=true on the seed object.
          - If SAP returns ioc:inactiveObjects → collect all sub-object refs (Bug 15 fix)
          - If SAP returns chkl:messages with errors → fail fast (syntax errors in source)
          - If SAP returns empty or success → object is already active, nothing to do

        Phase 2 (batch activate): POST all collected refs with no preaudit flag.
          - Empty response body → activation succeeded
          - chkl:messages with type="E" → syntax/semantic errors in sub-objects
          - ioc:inactiveObjects → still more deps (report remaining list to user)

        This replaces the old single-shot activation that only sent the CLAS/OC root ref
        and failed silently when the class had inactive method includes (CLAS/OM/*) or
        setup objects (CLAS/OSU). (Bug 13 + Bug 15 fix)

        Returns:
            dict with 'success' (bool), 'errors' (list), 'warnings' (list), 'response' (str)
        """
        # `object_url` may be a LIST of (name, url) pairs, in which case every one of
        # them seeds the same pre-audit. That is what lets SAP resolve references
        # BETWEEN the objects: activating a domain, its data element and the table
        # over both, one at a time, fails on the table until the other two are active,
        # and the failure ("Nametab cannot be generated") names neither of them.
        # Sent together, SAP orders them itself.
        if isinstance(object_url, (list, tuple)):
            seeds = [(n, u) for n, u in object_url]
            if not seeds:
                return {'success': False, 'activation_executed': False,
                        'check_executed': False, 'generation_executed': False,
                        'errors': [{'message': 'no objects to activate', 'type': 'E',
                                    'object': '', 'line': '0', 'href': ''}],
                        'warnings': [], 'response': ''}
            # The first seed labels the errors and the 403 recovery path.
            object_name, object_url = seeds[0]
        else:
            seeds = [(object_name, object_url)]

        object_type = self._extract_object_type(object_url)
        parent_uri = self._extract_parent_uri(object_url)

        ADT_CORE_NS = 'http://www.sap.com/adt/core'

        headers = self._get_headers(
            'application/xml',
            'application/vnd.sap.adt.objectactivation.result.v1+xml'
        )

        seed_refs = ''.join(
            f'<adtcore:objectReference adtcore:uri="{self._include_context(u)}"'
            f' adtcore:type="{self._extract_object_type(u)}"'
            f' adtcore:name="{n}"'
            f' adtcore:parentUri="{self._extract_parent_uri(u)}"/>'
            for n, u in seeds
        )
        seed_body = (
            f'<?xml version="1.0" encoding="UTF-8"?>'
            f'<adtcore:objectReferences xmlns:adtcore="{ADT_CORE_NS}">'
            f'{seed_refs}'
            f'</adtcore:objectReferences>'
        )

        # ── Phase 1: pre-audit ──────────────────────────────────────────────────
        if self.debug_enabled:
            self._debug(f"[DEBUG] activate_object phase 1 (pre-audit): {object_name} ({object_type})")

        r1 = self._request_with_csrf_retry(
            'post', f"{self.url}/sap/bc/adt/activation",
            headers=headers,
            data=seed_body,
            params={'method': 'activate', 'preauditRequested': 'true'},
        )

        if r1.status_code == 403:
            return self._handle_activation_403(r1, object_name, object_url, seed_body, headers)

        if r1.status_code != 200:
            # A refused pre-audit leaves the seed enqueued in this context; without
            # this every later push and activation of it reads "currently editing".
            self.end_own_context()
            return {
                'success': False, 'activation_executed': False, 'check_executed': False,
                'generation_executed': False,
                'errors': [{'message': f'HTTP {r1.status_code} - Activation pre-audit failed'
                                       + _sap_said(r1.text),
                            'type': 'E', 'object': object_name, 'line': '0', 'href': ''}],
                'warnings': [], 'response': r1.text[:4000]
            }

        p1 = self._parse_activation_response(r1, object_name)

        if self.debug_enabled:
            self._debug(f"[DEBUG] activate_object phase 1 result: success={p1['success']}, "
                        f"ioc_refs={len(p1['ioc_refs'])}, errors={len(p1['errors'])}")

        # Phase 1 returned hard errors (syntax errors) — no point proceeding
        if p1['errors'] and any(e.get('type') in ('E', 'A', 'X') for e in p1['errors']):
            return p1

        # Phase 1 succeeded outright (empty body or activationExecuted=true with no ioc_refs)
        if p1['success'] and not p1['ioc_refs']:
            return p1

        # ── Phase 2: batch activate ─────────────────────────────────────────────
        # Collect refs: start from ioc_refs if SAP returned them, else use seed ref
        if p1['ioc_refs']:
            refs = p1['ioc_refs']
            if self.debug_enabled:
                self._debug(f"[DEBUG] activate_object phase 2: activating {len(refs)} refs from ioc:inactiveObjects")
        else:
            # Every seed, not just the first -- otherwise a multi-object activation
            # whose pre-audit returned no sub-objects would quietly activate one.
            refs = [(u, self._extract_object_type(u), n) for n, u in seeds]

        batch = ''.join(
            f'<adtcore:objectReference adtcore:uri="{uri}" adtcore:type="{t}" adtcore:name="{n}"/>'
            for uri, t, n in refs
        )
        batch_body = (
            f'<?xml version="1.0" encoding="UTF-8"?>'
            f'<adtcore:objectReferences xmlns:adtcore="{ADT_CORE_NS}">'
            f'{batch}'
            f'</adtcore:objectReferences>'
        )

        r2 = self._request_with_csrf_retry(
            'post', f"{self.url}/sap/bc/adt/activation",
            headers=headers,
            data=batch_body,
            params={'method': 'activate'},
        )

        if r2.status_code == 403:
            return self._handle_activation_403(r2, object_name, object_url, batch_body, headers)

        if r2.status_code != 200:
            return {
                'success': False, 'activation_executed': False, 'check_executed': False,
                'generation_executed': False,
                'errors': [{'message': f'HTTP {r2.status_code} - Batch activation failed'
                                       + _sap_said(r2.text),
                            'type': 'E', 'object': object_name, 'line': '0', 'href': ''}],
                'warnings': [], 'response': r2.text[:4000]
            }

        p2 = self._parse_activation_response(r2, object_name)

        if self.debug_enabled:
            self._debug(f"[DEBUG] activate_object phase 2 result: success={p2['success']}, "
                        f"ioc_refs={len(p2['ioc_refs'])}, errors={len(p2['errors'])}")

        # If phase 2 still returned ioc:inactiveObjects, activation is incomplete
        if p2['ioc_refs']:
            remaining = [n for _, _, n in p2['ioc_refs']]
            p2['success'] = False
            p2['errors'].append({
                'type': 'E',
                'message': (f'Activation incomplete — SAP still reports inactive sub-objects after batch activate: '
                            f'{", ".join(remaining)}. Activate manually in SE24 or Eclipse ADT.'),
                'object': object_name, 'line': '0', 'href': ''
            })

        return p2

    def end_own_context(self):
        """End this client's stateful ADT context, releasing every enqueue it holds.

        A refused activation pre-audit leaves the object enqueued in the session that sent
        it (NS4 2026-12-15: lock OK before, "User ... is currently editing" after, from the
        same context; NR4 the same with SM12 reported empty). Nothing short of ending the
        context releases it -- lock->unlock in the same context does not. The request that
        ends it is adt_sessions' (stateless, carrying the context's own cookies); the next
        call opens a fresh context. Returns True when SAP answered 200.
        """
        try:
            import adt_sessions
            cookies = adt_sessions.session_cookies(self.session.cookies)
            if not cookies:
                return False
            status = adt_sessions.close_context(
                {'url': self.url, 'client': getattr(self, 'client', ''), 'cookies': cookies},
                verify=self.session.verify, timeout=self.timeout_short)
        except Exception:  # noqa: BLE001 -- a failed close changes nothing
            return False
        for c in list(self.session.cookies):
            if c.name == 'sap-contextid':
                self.session.cookies.clear(c.domain, c.path, c.name)
        self.csrf_token = None
        return status == 200

    def _include_context(self, object_url):
        """An include's activation URI, with `?context=<master>` when it has several.

        An include used by more than one master program (a program include INCLUDEd in
        two classes' methods) is refused without one: HTTP 400 "REPS ... is used in
        multiple master programs" (NR4 and NS4, 2026-12-15). Eclipse asks the user for the
        master; SAP lists them at <include>/mainprograms, and activating in the first one's
        context activates the include (NS4: activationExecuted=true). A refused pre-audit
        also left the include enqueued in this stateful session, so every later push and
        activation read "User ... is currently editing" with SM12 apparently clean.
        """
        if '/programs/includes/' not in object_url or '?' in object_url:
            return object_url
        try:
            r = self.session.get(f"{self.url}{object_url}/mainprograms",
                                 headers=self._get_headers('application/*'),
                                 timeout=self.timeout_short)
        except Exception:  # noqa: BLE001 -- no context is what was sent before
            return object_url
        if getattr(r, 'status_code', None) != 200:
            return object_url
        masters = re.findall(r'adtcore:uri="([^"]+)"', r.text or '')
        if len(masters) < 2:
            return object_url
        return f"{object_url}?context={quote(masters[0], safe='')}"

    def _handle_activation_403(self, response, object_name, object_url, activation_body, headers):
        """Handle 403 during activation (stale enqueue lock). Clears lock and retries once.

        IMPORTANT (2026-10-17, found live on RISE DEV during a real session): a 403 here
        is the classic SAP editor lock (message EU510, "User X is already editing Y"),
        NOT the ADT-session lock `lock_object`/`unlock_object` manage. `clear_enqueue_lock`
        does a lock->unlock cycle AS THE SAME USER to try to clear a leftover from this
        tool's own prior session -- but SAP's classic enqueue is cumulative per user: if a
        DIFFERENT live session (most commonly a SAP GUI window logged on as the SAME shared
        service user this tool uses) is ALSO holding the object open in change mode (SE38/
        SE80/SE24/SE11 "Change" rather than "Display"), this self lock->unlock cycle
        SUCCEEDS on its own leg and returns True -- but does nothing to the OTHER session's
        lock, because it was never this cycle's lock to release. The result: the retry
        activation gets the IDENTICAL 403 again, and `is_object_locked()`'s `/sap/bc/adt/
        locks` GET keeps answering `{'locked': False}` throughout, because that endpoint
        only reports ADT-session locks, not the classic kernel enqueue a GUI edit holds.
        No further automated retry here can fix this -- only ending the other session can.
        """
        error_msg = f'HTTP 403 - Activation failed'
        try:
            text = response.text or ''
            # Only an editor lock is a lock. Any 403 carries T100KEY-V1, and reading
            # it as "the user holding the lock" turned SAP's EU522 ("Changes to
            # LZFGV01 are forbidden by SAP*" -- a generated include) into "locked by
            # LZFGV01, delete it in SM12" (NS4, 2026-12-15). Anything that is not
            # EU510 is reported in SAP's own words.
            msg_id = re.search(r'<entry key="T100KEY-(?:MSG)?ID">([^<]*)</entry>', text)
            msg_no = re.search(r'<entry key="T100KEY-(?:MSG)?NO">([^<]*)</entry>', text)
            t100 = ((msg_id.group(1).strip() if msg_id else ''),
                    (msg_no.group(1).strip() if msg_no else ''))
            is_lock = (t100 == ('EU', '510') or 'zaten' in text or 'already editing' in text
                       or (not any(t100) and 'T100KEY-V1' in text))
            if not is_lock:
                own = re.search(r'<message[^>]*>([^<]+)</message>', text)
                if own:
                    error_msg = (f'{object_name}: {own.group(1).strip()}'
                                 + (f' ({t100[0]}{t100[1]})' if any(t100) else ''))
            if is_lock:
                user_match = re.search(r'<entry key="T100KEY-V1">([^<]+)</entry>', text)
                if not user_match:
                    user_match = re.search(r"<entry key='T100KEY-V1'>([^<]+)</entry>", text)
                lock_user = user_match.group(1).strip() if user_match else 'another user'
                current_user = self.user.upper() if hasattr(self, 'user') and self.user else ''
                if lock_user.upper() == current_user:
                    if self.debug_enabled:
                        self._debug(f"[DEBUG] _handle_activation_403 - same user ({lock_user}) has lock, clearing")
                    if self.clear_enqueue_lock(object_url):
                        self.fetch_csrf_token()
                        retry = self.session.post(
                            f"{self.url}/sap/bc/adt/activation",
                            headers=headers,
                            data=activation_body,
                            params={'method': 'activate'},
                            timeout=self.timeout_default
                        )
                        self._update_cookies(retry)
                        if retry.status_code == 200:
                            return self._parse_activation_response(retry, object_name)
                        # The self lock->unlock cycle above reported success, yet the
                        # retry STILL 403s -- that combination is diagnostic, not just
                        # bad luck: it means this user's OWN session/handle was never
                        # the lock holder in the first place (see docstring). Telling
                        # the user "lock cleared but still failed" without that context
                        # reads as a mystery each time and sends them to SM12 hunting
                        # for a row that a plain object-name search frequently misses
                        # (the enqueue argument is not always a literal name match).
                        error_msg = (
                            f'{object_name}: a second, LIVE session under the SAME user '
                            f'({lock_user}) is holding this open in change mode -- most '
                            f'likely a SAP GUI window on SE38/SE80/SE24/SE11 that is NOT '
                            f'merely displaying it but actively editing it. This tool\'s own '
                            f'lock->unlock self-test just ran and succeeded, which proves the '
                            f'object was never locked by THIS session to begin with; nothing '
                            f'further can be retried automatically.\n'
                            f'FIRST, check for that open GUI/editor window under user '
                            f'{lock_user} and close it (or switch it to Display) -- this is '
                            f'the fastest fix and the actual cause in most real cases.\n'
                            f'If no such window exists, go to SM12: do NOT filter by object '
                            f'name alone (the enqueue argument often will not match a plain '
                            f'text search) -- filter by USER = {lock_user} only, scan the '
                            f'resulting list for this object, and delete that entry.'
                            + _sap_said(text)
                        )
                    else:
                        error_msg = (
                            f'{object_name}: locked by {lock_user} (same user), and this '
                            f'tool\'s own clear attempt failed outright. In SM12, filter by '
                            f'USER = {lock_user} only (not by object name) and delete the '
                            f'matching entry.' + _sap_said(text)
                        )
                else:
                    error_msg = (
                        f'{object_name}: locked by {lock_user}. In SM12, filter by '
                        f'USER = {lock_user} only (not by object name) and delete the '
                        f'matching entry, or ask that user to close their session.'
                        + _sap_said(text)
                    )
        except Exception:
            pass
        return {
            'success': False, 'activation_executed': False, 'check_executed': False,
            'generation_executed': False,
            'errors': [{'message': error_msg, 'type': 'E', 'object': object_name, 'line': '0', 'href': ''}],
            'warnings': [], 'response': response.text[:4000]
        }

    def search_objects(self, query, max_results=100, obj_type=None):
        """Search for ABAP objects, optionally narrowed to one ADT type.

        obj_type goes to SAP as `objectType` rather than being filtered out of the
        answer here. quickSearch caps at maxResults BEFORE any client-side filter
        runs, so on a system with thousands of Z objects the cap was spent on
        whatever sorted first and the filter then found nothing: measured on NS4
        2026-09-03, `Z*` + PROG/P returned 0 rows at maxResults=10, 1 at 200 and
        12 at 1000, while the same search with objectType=PROG/P returned 50 rows
        of PROG/P at maxResults=50. Nothing in the empty answer said it had been
        truncated, so it read as "this system has no Z programs".

        Accepts either granularity SAP does -- 'PROG' matches PROG/I and PROG/P,
        'PROG/P' just the one.
        """
        headers = self._get_headers('application/xml')

        params = {
            'operation': 'quickSearch',
            'query': query,
            'maxResults': max_results
        }
        if obj_type:
            params['objectType'] = str(obj_type).strip().upper()

        response = self.session.get(
            f"{self.url}/sap/bc/adt/repository/informationsystem/search",
            headers=headers,
            params=params,
            timeout=self.timeout_short
        )

        if response.status_code == 200:
            return response.text
        else:
            raise SAPADTError(
                f"Search failed",
                status_code=response.status_code,
                response_text=response.text[:4000]
            )

    def get_package_contents(self, package_name):
        """Get package contents"""
        headers = self._get_headers('application/vnd.sap.as+xml', 'application/vnd.sap.adt.core.v1+xml')

        response = self._request_with_csrf_retry(
            'post', f"{self.url}/sap/bc/adt/repository/nodestructure",
            headers=headers,
            params={
                'parent_type': 'DEVC/K',
                'parent_name': package_name,
                'withShortDescriptions': 'true'
            },
            data='',
            timeout=self.timeout_short,
        )

        if response.status_code == 200:
            return response.text
        else:
            raise SAPADTError(
                f"Failed to get package contents",
                status_code=response.status_code,
                response_text=response.text[:4000]
            )

    def is_object_in_transport(self, object_name, transport):
        """True if `object_name` (its R3TR entry or ANY of its LIMU includes) is
        already recorded in `transport` OR one of that request's S-tasks (E071).

        Why: on some SAP systems the lock response carries NO CORRNR for an
        existing object even though the addobject pre-registration (or a manual
        SE09 'Include Objects') DID record it in the user's task — and the
        subsequent source PUT then lands in that task, not a ghost (verified live
        on INDEX S/4HANA: ZAI_CL_URN_TOOLS -> task IEDK937131 of IEDK937129).
        The no-CORRNR ghost guard must therefore VERIFY real coverage instead of
        assuming a ghost; this method is that check.

        Conservative: returns False on any query failure or empty result, so the
        caller keeps its existing refuse/bypass behavior when coverage is unknown.
        """
        obj = (object_name or '').upper().strip()
        if not obj or not transport:
            return False
        tr = transport.upper().strip()

        # Every request/task that holds this object. LIMU includes are stored as
        # 'CLASSNAME            METHOD' (space-padded), R3TR as the bare name, so
        # match the bare name and the space-padded variant — NOT a bare prefix
        # (which would also match ZAI_CL_FOO_BAR).
        esc = obj.replace("'", "''")
        try:
            # What "counts" as coverage: the transport itself plus all of its S-tasks.
            tasks = self._table_rows(f"SELECT TRKORR FROM E070 WHERE STRKORR = '{tr}'", 50)
            covered = [tr] + [r['TRKORR'] for r in tasks if r.get('TRKORR')]
            named = ', '.join(f"'{t}'" for t in covered)
            return bool(self._table_rows(
                f"SELECT TRKORR FROM E071 WHERE TRKORR IN ( {named} )\n"
                f"AND ( OBJ_NAME = '{esc}' OR OBJ_NAME LIKE '{esc} %' )", 1))
        except Exception:  # audit: empty-ok unknown coverage: the caller keeps its refusal
            return False

    def register_object_in_transport(self, object_name, transport, object_type='class'):
        """Pre-register object as an R3TR catch-all entry in the target transport.

        Without an R3TR CLAS/INTF/PROG entry, SAP CTS records each touched
        class-pool include (CLSD, CPUB, CPRI, CPRO, CCDEF, CCIMP, CM0xx) as a
        separate LIMU entry. When SAP activation touches an include NOT already
        owned by any transport, CTS auto-creates a new K+S pair ("Generated
        Request for Change Recording") — one ghost transport per touched
        include. A single push that adds a new method declaration can spawn
        2–3 ghost transports this way.

        This call adds an R3TR <type> <name> catch-all entry so CTS attributes
        every subsequent include change to the caller's transport. Idempotent —
        SAP accepts a duplicate add as a no-op.

        Tries multiple REST endpoint patterns because SAP ADT doesn't document
        this operation consistently across NetWeaver / S/4HANA versions. Returns
        status dict; never raises — the push should proceed even if
        registration fails, with a clear WARN + SE09 fallback instruction.

        Args:
            object_name: ABAP object name (e.g., 'ZAI_CL_MM_TOOLS')
            transport: K-type workbench transport (e.g., 'IEDK936301')
            object_type: Normalized object type ('class'/'clas'/'interface'/
                         'intf'/'program'/'prog'/'functiongroup'/'fugr')

        Returns:
            dict with keys:
                registered (bool): True if R3TR entry was added (or already present)
                method (str|None): REST path that succeeded
                status_code (int): HTTP status from the last attempt
                error (str): Error text on failure
        """
        type_map = {
            'class': 'CLAS', 'clas': 'CLAS',
            'interface': 'INTF', 'intf': 'INTF',
            'program': 'PROG', 'prog': 'PROG', 'report': 'PROG',
            'functiongroup': 'FUGR', 'fugr': 'FUGR',
        }
        otype = type_map.get((object_type or '').lower())
        if not otype:
            return {'registered': False, 'method': None, 'status_code': 0,
                    'error': f'Unsupported object type for R3TR registration: {object_type}'}
        if not transport:
            return {'registered': False, 'method': None, 'status_code': 0,
                    'error': 'transport is required'}

        name_upper = object_name.upper()
        trkorr = transport.upper()

        if not self.csrf_token:
            self.fetch_csrf_token()

        # ADDOBJECT payload — the REAL "include existing object in request" contract.
        #
        # GHOST-TRANSPORT FIX (v1.3.1): the previous payload POSTed
        #   <tm:root><tm:request tm:number><tm:object tm:pgmid tm:type tm:name/>
        # to /cts/transportrequests/<TR>. Verified live (2026-06-09): that returns
        # HTTP 200 but writes NO E071 row for an already-existing object — a silent
        # no-op, which is exactly why method changes on transport-less existing
        # classes still ghosted. Confirmed from SAP source (CL_CTS_ADT_TM_RES_REQUEST_CONT
        # ->put -> add_objects -> CL_CTS_REST_API_IMPL~add_object_to_request ->
        # FM TRINT_APPEND_TO_COMM_ARRAYS) that the operation Eclipse uses to record an
        # existing object into a request is:
        #   PUT /sap/bc/adt/cts/transportrequests/<TRKORR>
        #   Accept/Content-Type: application/vnd.sap.adt.transportorganizer.v1+xml
        #   Body: tm:root tm:useraction="addobject" -> tm:request tm:number ->
        #         tm:abap_object tm:pgmid tm:type tm:name
        # The handler self-locks the request when no ?lockHandle is supplied. Success
        # is HTTP 200; TRINT_APPEND_TO_COMM_ARRAYS writes the E071 catalog row so the
        # subsequent object lock returns CORRNR and the push records into THIS transport
        # instead of a ghost. If this call silently fails, the push_object GHOST-IMMINENT
        # guard (no CORRNR on lock) still refuses before the PUT — no ghost is created.
        # Body schema confirmed from SAP's own client EMF model
        # (com.sap.adt.tm.model transportmanagment.xsd): tm:root carries BOTH
        # tm:useraction AND tm:number (the backend add_objects reads the target trkorr
        # from user_action-number = root@number); the object element is tm:abap_object
        # with tm:pgmid/tm:type/tm:name, nested under tm:request. Omitting root@number
        # yields HTTP 400 (ADT_TM_ exception) — the trkorr comes out empty.
        xml_body = (
            '<?xml version="1.0" encoding="UTF-8"?>\n'
            '<tm:root xmlns:tm="http://www.sap.com/cts/adt/tm" '
            'xmlns:adtcore="http://www.sap.com/adt/core" '
            f'tm:useraction="addobject" tm:number="{trkorr}">\n'
            f'  <tm:request tm:number="{trkorr}">\n'
            f'    <tm:abap_object tm:pgmid="R3TR" tm:type="{otype}" tm:name="{name_upper}"/>\n'
            '  </tm:request>\n'
            '</tm:root>'
        )

        target_url = f'{self.url}/sap/bc/adt/cts/transportrequests/{trkorr}'
        tm_ct = 'application/vnd.sap.adt.transportorganizer.v1+xml'

        # Context-scoped CSRF prefetch (critical).
        # Tokens fetched from /sap/bc/adt/discovery are scoped to that context;
        # SAP rejects them on /cts/* with a misleading "CSRF token validation
        # failed" 403. Fetching a fresh token from the target URL binds it to
        # the CTS context.
        try:
            fetch_headers = self._get_headers(accept_type='*/*')
            fetch_headers['X-CSRF-Token'] = 'Fetch'
            fetch_resp = self.session.get(
                target_url, headers=fetch_headers, timeout=self.timeout_short
            )
            ctx_token = fetch_resp.headers.get('X-CSRF-Token')
            if ctx_token and ctx_token.lower() not in ('required', 'fetch'):
                self.csrf_token = ctx_token  # re-use for subsequent CTS calls
        except Exception as e:
            if self.debug_enabled:
                self._debug(f'[DEBUG] register_object_in_transport - CSRF prefetch failed: {str(e)[:150]}')

        try:
            headers = self._get_headers(accept_type=tm_ct, content_type=tm_ct)
            if self.debug_enabled:
                self._debug(f'[DEBUG] register_object_in_transport - PUT addobject {target_url}')
            response = self.session.put(
                target_url, data=xml_body.encode('utf-8'), headers=headers, timeout=self.timeout_short
            )
            if response.status_code in (200, 201, 204):
                if self.debug_enabled:
                    self._debug('[DEBUG] register_object_in_transport - addobject success')
                return {'registered': True, 'method': 'addobject',
                        'status_code': response.status_code, 'error': ''}
            return {'registered': False, 'method': None,
                    'status_code': response.status_code,
                    'error': f'HTTP {response.status_code}: {(response.text or "")[:200]}'}
        except Exception as e:
            return {'registered': False, 'method': None, 'status_code': 0,
                    'error': f'{type(e).__name__}: {str(e)[:200]}'}

    def _request_entries(self, trkorr):
        """The object entries recorded directly in one request or task, as SAP lists them:
        [{pgmid, type, name, position}]. Raises when SAP does not answer with the request.

        A request also lists its tasks' entries (tm:task, tm:all_objects); those are not its
        own and are left out. The GET renews the CSRF token for /cts/*, as addobject does.
        """
        tm = '{http://www.sap.com/cts/adt/tm}'
        headers = self._get_headers(accept_type='application/vnd.sap.adt.transportorganizer.v1+xml')
        headers['X-CSRF-Token'] = 'Fetch'
        resp = self.session.get(f'{self.url}/sap/bc/adt/cts/transportrequests/{trkorr}',
                                headers=headers, timeout=self.timeout_short)
        token = resp.headers.get('X-CSRF-Token')
        if token and token.lower() not in ('required', 'fetch'):
            self.csrf_token = token
        if resp.status_code != 200:
            raise SAPADTError(f'{trkorr} could not be read: HTTP {resp.status_code}: '
                              f'{adt_reason_from_text(resp.text or "")}')
        root = ET.fromstring(resp.text)
        holders = [el for tag in ('request', 'task') for el in root.iter(tm + tag)
                   if (el.get(tm + 'number') or '').upper() == trkorr]
        if not holders:
            raise SAPADTError(f'{trkorr} is not in the answer SAP gave for it')
        return [{key: o.get(tm + key) or '' for key in ('pgmid', 'type', 'name', 'position')}
                for el in holders for o in el.findall(tm + 'abap_object')]

    def remove_object_from_transport(self, object_name, transport, object_type='class'):
        """Remove an object's entry from a transport request/task (the inverse of
        register_object_in_transport's addobject). Cleans up a mis-placed entry (e.g. a
        K-request-level row) or an orphaned include in a ghost.

        PUT /sap/bc/adt/cts/transportrequests/<TRKORR>, tm:root[useraction=removeobject] >
        tm:request > tm:abap_object[pgmid,type,name,position]. SAP finds the row by its
        POSITION (E071-AS4POS): without it the call answers 200 and removes nothing (NS4,
        SAP_BASIS 816, 2026-12-23). So the request is read first for the position, and again
        afterwards: `removed` means the entry is gone, not that SAP answered 200.

        Returns {removed, verified, status_code, error}. Never raises.
        """
        type_map = {
            'class': 'CLAS', 'clas': 'CLAS',
            'interface': 'INTF', 'intf': 'INTF',
            'program': 'PROG', 'prog': 'PROG', 'report': 'PROG',
            'functiongroup': 'FUGR', 'fugr': 'FUGR',
        }
        otype = type_map.get((object_type or '').lower())
        if not otype:
            # Accept a RAW SAP type too (DEVC, TABL, DOMA, DDLS ...). Stripping
            # entries out of a request means working from E071, where the type is
            # already in SAP's own spelling -- mapping it back to an engine name
            # first would need a table covering every type SAP has.
            raw = (object_type or '').strip().upper()
            if raw.isalnum() and 3 <= len(raw) <= 4:
                otype = raw
        if not otype:
            return {'removed': False, 'verified': False, 'status_code': 0,
                    'error': f'Unsupported object type for removeobject: {object_type}'}
        if not transport:
            return {'removed': False, 'verified': False, 'status_code': 0, 'error': 'transport is required'}

        trkorr = transport.upper()
        wanted = (otype, ' '.join(object_name.upper().split()))

        def recorded():
            return [e for e in self._request_entries(trkorr)
                    if (e['type'].upper(), ' '.join(e['name'].upper().split())) == wanted]

        status = 0
        try:
            entries = recorded()
            if not entries:
                return {'removed': False, 'verified': True, 'status_code': 0,
                        'error': (f'{otype} {wanted[1]} is not recorded in {trkorr} itself. '
                                  f'An entry of its task is removed by passing the task number')}
            entry = entries[0]
            esc = self._xml_escape
            position = f' tm:position="{esc(entry["position"])}"' if entry['position'] else ''
            xml_body = (
                '<?xml version="1.0" encoding="UTF-8"?>\n'
                '<tm:root xmlns:tm="http://www.sap.com/cts/adt/tm" '
                f'tm:useraction="removeobject" tm:number="{trkorr}">\n'
                f'  <tm:request tm:number="{trkorr}">\n'
                f'    <tm:abap_object tm:pgmid="{esc(entry["pgmid"])}" tm:type="{otype}" '
                f'tm:name="{esc(entry["name"])}"{position}/>\n'
                '  </tm:request>\n'
                '</tm:root>'
            )
            tm_ct = 'application/vnd.sap.adt.transportorganizer.v1+xml'
            response = self.session.put(
                f'{self.url}/sap/bc/adt/cts/transportrequests/{trkorr}',
                data=xml_body.encode('utf-8'), timeout=self.timeout_short,
                headers=self._get_headers(accept_type=tm_ct, content_type=tm_ct))
            status = response.status_code
            if status not in (200, 201, 204):
                return {'removed': False, 'verified': True, 'status_code': status,
                        'error': f'HTTP {status}: {adt_reason_from_text(response.text or "")}'}
            if len(recorded()) < len(entries):
                return {'removed': True, 'verified': True, 'status_code': status, 'error': ''}
            return {'removed': False, 'verified': True, 'status_code': status,
                    'error': (f'SAP answered HTTP {status} but {otype} {wanted[1]} is still '
                              f'recorded in {trkorr}')}
        except Exception as e:
            return {'removed': False, 'verified': False, 'status_code': status,
                    'error': f'{type(e).__name__}: {str(e)[:200]}'}

    def transport_check(self, object_url, operation='', devclass='', link_up=False):
        """Pre-write transport check (READ-ONLY) — the check Eclipse runs before locking an
        object: does it need a transport, which open requests/tasks may record it, is it locked
        in a foreign request. Contract confirmed from CL_CTS_ADT_RES_CHECK ->
        CTS_WBO_API_CHECK_OBJECTS (no lock, no DB change):
          POST /sap/bc/adt/cts/transportchecks  (Content-Type/Accept application/xml; asXML)
          Body: asx:abap > DATA > URI(=object url) [+ OPERATION='I' & DEVCLASS for create]
          optional ?linkUpMode=MultipleRequests to resolve foreign-lock link-up.

        Returns {ok, result, recording_required, existing_req_only,
                 requests:[{trkorr,trfunction,as4user,as4text}],
                 locks:[{trkorr,as4user,as4text,foreign}], messages:[...]} or {ok:False,error}.
        """
        import xml.etree.ElementTree as ET
        # OPERATION is SAP's code, not a word: 'I' for a create, empty for an existing object.
        # 2026-12-10: an agent sent "modify" and got a 400 ExceptionInvalidData whose text was cut
        # before the reason, so nobody could tell a wrong argument from a missing authorisation.
        op = (operation or '').strip().upper()
        if op not in ('', 'I'):
            return {'ok': False, 'error': 'invalid_operation',
                    'message': (f"operation={operation!r} is not an SAP code: leave it empty for an "
                                "existing object, or pass 'I' (with package) for a create. Nothing was sent.")}
        if not self.csrf_token:
            self.fetch_csrf_token()
        url = f'{self.url}/sap/bc/adt/cts/transportchecks'
        params = {'linkUpMode': 'MultipleRequests'} if link_up else {}
        body = (
            '<?xml version="1.0" encoding="UTF-8"?>'
            '<asx:abap xmlns:asx="http://www.sap.com/abapxml" version="1.0"><asx:values><DATA>'
            f'<OPERATION>{op}</OPERATION>'
            f'<DEVCLASS>{self._xml_escape(devclass or "")}</DEVCLASS>'
            f'<URI>{self._xml_escape(object_url)}</URI>'
            '</DATA></asx:values></asx:abap>'
        )
        # CTS-context CSRF prefetch (a /discovery-scoped token is rejected on /cts/* with 403).
        try:
            fh = self._get_headers(accept_type='application/xml'); fh['X-CSRF-Token'] = 'Fetch'
            fr = self.session.get(url, headers=fh, timeout=self.timeout_short)
            tok = fr.headers.get('X-CSRF-Token')
            if tok and tok.lower() not in ('fetch', 'required'):
                self.csrf_token = tok
        except Exception:
            pass
        # Accept '*/*' — the transportchecks asXML content handler 406s a specific
        # 'application/xml' Accept; '*/*' lets the server pick its asXML serializer.
        headers = self._get_headers(accept_type='*/*', content_type='application/xml')
        try:
            resp = self.session.post(url, params=params, data=body.encode('utf-8'),
                                     headers=headers, timeout=self.timeout_short)
        except Exception as e:
            return {'ok': False, 'error': f'{type(e).__name__}: {str(e)[:200]}'}
        if resp.status_code not in (200, 201):
            # SAP's own sentence, not the first 200 characters of its XML envelope (which end
            # inside the namespace declarations, before the message).
            reason = adt_reason_from_text(resp.text or '')
            return {'ok': False, 'error': f'HTTP {resp.status_code}: {reason}'}

        def _local(tag):
            return tag.split('}')[-1] if '}' in tag else tag

        def _first(el, name):
            for e in el.iter():
                if _local(e.tag) == name and (e.text or '').strip():
                    return e.text.strip()
            return ''

        def _container(el, name):
            for e in el.iter():
                if _local(e.tag) == name:
                    return e
            return None

        try:
            root = ET.fromstring(resp.text)
        except Exception as e:
            return {'ok': False, 'error': f'parse: {str(e)[:150]}', 'raw': (resp.text or '')[:300]}

        out = {'ok': True, 'result': _first(root, 'RESULT'),
               'recording_required': (_first(root, 'RECORDING') == 'X' or _first(root, 'KORRFLAG') == 'X'),
               'existing_req_only': _first(root, 'EXISTING_REQ_ONLY') == 'X',
               'requests': [], 'locks': [], 'messages': []}
        me = (self.user or '').upper()
        reqs = _container(root, 'REQUESTS')
        if reqs is not None:
            for cr in reqs:
                if _local(cr.tag) in ('CTS_REQUEST', 'item'):
                    tr = _first(cr, 'TRKORR')
                    if tr:
                        out['requests'].append({
                            'trkorr': tr, 'trfunction': _first(cr, 'TRFUNCTION'),
                            'as4user': _first(cr, 'AS4USER'), 'as4text': _first(cr, 'AS4TEXT')})
        locks = _container(root, 'LOCKS')
        if locks is not None:
            for lk in locks:
                if _local(lk.tag) in ('CTS_OBJECT_LOCK', 'item'):
                    tr = _first(lk, 'TRKORR')
                    usr = _first(lk, 'AS4USER')
                    if tr:
                        out['locks'].append({'trkorr': tr, 'as4user': usr,
                                             'as4text': _first(lk, 'AS4TEXT'),
                                             'foreign': bool(usr and usr.upper() != me)})
        msgs = _container(root, 'MESSAGES')
        if msgs is not None:
            for m in msgs:
                t = _first(m, 'TEXT') or (m.text or '').strip()
                if t:
                    out['messages'].append(t)
        return out

    def list_runtime_dumps(self, max_results=10):
        """List recent ABAP short dumps (ST22) via the ADT runtime feed — READ-ONLY.

        Eclipse's "ABAP Runtime Dumps" view consumes this atom feed:
          GET /sap/bc/adt/runtime/dumps   (Accept: application/atom+xml)
        Each entry carries the dump title (exception/category), timestamp, author
        (user), and a link to the full dump text. Returns
        {ok, dumps:[{title, user, date, uri, categories}]} or {ok:False, error}.
        """
        import xml.etree.ElementTree as ET
        url = f'{self.url}/sap/bc/adt/runtime/dumps'
        # Accept '*/*' — the dumps feed handler 406s a bare 'application/atom+xml'
        # Accept on this stack; '*/*' lets the server pick its native feed type
        # (still atom), same lesson as transportchecks.
        headers = self._get_headers(accept_type='*/*')
        try:
            resp = self.session.get(url, headers=headers,
                                    params={'$top': str(max_results)},
                                    timeout=self.timeout_short)
        except Exception as e:
            return {'ok': False, 'error': f'{type(e).__name__}: {str(e)[:200]}'}
        if resp.status_code != 200:
            return {'ok': False, 'error': f'HTTP {resp.status_code}: {(resp.text or "")[:200]}'}
        try:
            root = ET.fromstring(resp.text)
        except Exception as e:
            return {'ok': False, 'error': f'parse: {str(e)[:150]}'}
        ns = {'a': 'http://www.w3.org/2005/Atom'}
        dumps = []
        for entry in root.findall('a:entry', ns):
            title = entry.findtext('a:title', default='', namespaces=ns)
            updated = entry.findtext('a:updated', default='', namespaces=ns) or \
                entry.findtext('a:published', default='', namespaces=ns)
            author = entry.findtext('a:author/a:name', default='', namespaces=ns)
            link = entry.find("a:link", ns)
            uri = link.get('href') if link is not None else ''
            # The first link is SAP GUI integration (/vit/runtime/dumps/..., 404 over
            # ADT); the readable detail is the one under /runtime/dump/.
            detail = next((ln.get('href') for ln in entry.findall('a:link', ns)
                           if '/runtime/dump/' in (ln.get('href') or '')), '')
            cats = [c.get('term') for c in entry.findall('a:category', ns) if c.get('term')]
            dumps.append({'title': title.strip(), 'user': author.strip(),
                          'date': updated.strip(), 'uri': uri, 'categories': cats,
                          'dump': detail})
            if len(dumps) >= max_results:
                break
        return {'ok': True, 'count': len(dumps), 'dumps': dumps}

    def get_runtime_dump(self, dump, sections=None, max_chars=6000):
        """Read one short dump's text (ST22 chapters) — READ-ONLY.

        `dump` is the `dump` link `list_runtime_dumps` returns (adt://<SID>/sap/bc/adt/
        runtime/dump/<id>, or the /sap/... path, or the bare id). The text comes from
        `.../runtime/dump/<id>/formatted` (the resource ARC-1 1.10.1 reads, MIT); it is
        ~450 KB with variable dumps, so it is split into chapters and only the ones a
        diagnosis needs are returned unless `sections` names others.
        """
        ref = str(dump or '').strip()
        if not ref:
            return {'ok': False, 'error': 'no dump given (pass the `dump` link from the list)'}
        if '/sap/bc/adt/' in ref:
            path = '/sap/bc/adt/' + ref.split('/sap/bc/adt/', 1)[1]
        else:
            path = DUMP_PATH + ref
        if '/vit/runtime/dumps/' in path:
            path = path.replace('/vit/runtime/dumps/', '/runtime/dump/')
        path = path.split('?')[0].rstrip('/')
        if path.endswith('/formatted'):
            path = path[:-len('/formatted')]
        # The id comes from outside: one path segment under runtime/dump, or the read would go to
        # whatever ADT address the text names (ARC-1 1.11.0 closed the same hole).
        dump_id = path[len(DUMP_PATH):] if path.startswith(DUMP_PATH) else ''
        plain = unquote(dump_id)
        if not dump_id or re.search(r'[/\\#\x00-\x1f]', dump_id) or re.search(r'(^|[/\\])\.\.?([/\\]|$)', plain):
            return {'ok': False, 'error': 'not a dump: pass the `dump` link from the list as it is'}
        try:
            resp = self.session.get(f'{self.url}{path}/formatted',
                                    headers=self._get_headers('text/plain'),
                                    timeout=self.timeout_default)
        except Exception as e:  # noqa: BLE001 - reported, never raised to the agent
            return {'ok': False, 'error': f'{type(e).__name__}: {str(e)[:200]}'}
        if resp.status_code != 200:
            return {'ok': False, 'error': f'HTTP {resp.status_code}',
                    'message': ('SAP has no readable detail for this dump over ADT (older '
                                'releases expose only the feed; deleted dumps 404). Open it '
                                'in ST22.'), 'path': path}
        out = parse_formatted_dump(resp.text, sections, max_chars)
        out.update({'ok': True, 'dump': path})
        return out

    def get_transport_info(self, object_url, dev_class=None, operation=None):
        """Get transport information for an object"""
        headers = self._get_headers()

        params = {}
        if dev_class:
            params['DEVCLASS'] = dev_class
        if operation:
            params['OPERATION'] = operation

        # Build request URL
        request_url = f"{self.url}{object_url}"
        if not request_url.endswith('/source/main'):
            request_url = request_url.rstrip('/') + '/source/main'

        response = self.session.get(
            request_url,
            headers=headers,
            params=params,
            timeout=self.timeout_short
        )

        # Transport info might be in headers
        transport = response.headers.get('X-sap-adt-transport')
        return transport or "No transport info available"

    def _extract_object_type(self, object_url):
        """Extract ADT object type from URL using centralized registry."""
        from object_types import get_adt_type_from_url
        return get_adt_type_from_url(object_url)

    def _extract_parent_uri(self, object_url):
        """Extract parent URI from object URL"""
        if '/source/main' in object_url:
            return object_url.replace('/source/main', '')
        return object_url.rsplit('/', 1)[0] if '/' in object_url else ''

    def create_object(self, obj_type, name, package_name, description, package_path, responsible=None, transport=None, max_retries=10):
        """Create a new ABAP object (class, interface, or program)

        Note: Automatically retries with different namespaces/media types based on error responses.
        Different SAP versions may require different combinations.
        """


        # Ensure we have CSRF token
        if not self.csrf_token:
            self.fetch_csrf_token()

        responsible_xml = responsible or self.user
        description = self._xml_escape(description)
        name_upper = name.upper()
        package_upper = package_name.upper()

        # Define creation attempts with different namespace/media type combinations
        # Format: (object_type_key, namespace, media_type, xml_element_name, object_path)
        attempts = []

        if obj_type == 'PROG/P':
            # Program creation attempts - namespace and media types may vary by SAP version
            attempts = [
                ('programs', 'http://www.sap.com/adt/programs/programs',
                 'application/vnd.sap.adt.programs.programs.v2+xml', 'programs', 'programs/programs'),
                ('programs_alt', 'http://www.sap.com/adt/programs',
                 'application/vnd.sap.adt.programs.programs', 'programs', 'programs/programs'),
                ('programs_v2', 'http://www.sap.com/adt/programs',
                 'application/vnd.sap.adt.program.v2+xml', 'programs', 'programs/programs'),
            ]
        elif obj_type == 'PROG/I':
            # Include creation attempts
            attempts = [
                ('includes', 'http://www.sap.com/adt/programs/includes',
                 'application/vnd.sap.adt.programs.includes.v2+xml', 'include', 'programs/includes'),
                ('includes_alt', 'http://www.sap.com/adt/programs/includes',
                 'application/vnd.sap.adt.programs.includes+xml', 'include', 'programs/includes'),
                ('includes_v3', 'http://www.sap.com/adt/programs/includes',
                 'application/vnd.sap.adt.programs.includes.v3+xml', 'include', 'programs/includes'),
            ]
        elif obj_type == 'CLAS/OC':
            attempts = [
                ('class', 'http://www.sap.com/adt/oo/classes',
                 'application/vnd.sap.adt.oo.classes.v4+xml', 'class', 'oo/classes'),
            ]
        elif obj_type == 'INTF/OI':
            attempts = [
                ('interface', 'http://www.sap.com/adt/oo/interfaces',
                 'application/vnd.sap.adt.oo.interfaces.v4+xml', 'interface', 'oo/interfaces'),
            ]
        else:
            # Point at the tool that DOES create this type instead of stopping dead.
            # This generic path only knows the four source objects below; every other
            # type has a dedicated creator, and finding that out used to cost a round
            # trip against SAP and a search through the tool list.
            dedicated = {
                'DOMA/DD': 'adt_create_domain',
                'DTEL/DE': 'adt_create_data_element',
                'TABL/DT': 'adt_create_ddic_shell (object_type="table")',
                'TABL/DS': 'adt_create_ddic_shell (object_type="structure")',
                'TTYP/DA': 'adt_create_table_type',
                'DDLS/DF': 'adt_create_cds_view',
                'DCLS/DL': 'adt_create_access_control',
                'DDLX/EX': 'adt_create_metadata_extension',
                'BDEF/BDO': 'adt_create_behavior_definition',
                'ENQU/DL': 'adt_create_lock_object',
                'TYPE/DT': 'adt_create_type_group',
                'MSAG': 'adt_message_class',
                'FUGR/F': 'adt_create_function_group',
                'DEVC/K': 'adt_create_package',
                'SRVB/SVB': 'adt_create_service_binding',
            }
            tool = dedicated.get(obj_type)
            if tool:
                raise ValueError(
                    f"Unsupported object type here: {obj_type}. This generic path handles "
                    f"PROG/P, PROG/I, CLAS/OC and INTF/OI only - use {tool} for this type."
                )
            raise ValueError(
                f"Unsupported object type: {obj_type}. This generic path handles PROG/P, "
                f"PROG/I, CLAS/OC and INTF/OI; other types have dedicated creators "
                f"(adt_create_domain, adt_create_cds_view, adt_create_table_type, ...). "
                f"If none fits, the type has no creator on this engine yet."
            )

        # Track tried combinations to avoid infinite loops
        tried_combinations = set()
        retry_queue = list(attempts)
        attempt_num = 0

        while retry_queue and attempt_num < max_retries:
            attempt_key, namespace, media_type, xml_element, object_path = retry_queue.pop(0)
            attempt_key_with_media = f"{attempt_key}|{media_type}"

            if attempt_key_with_media in tried_combinations:
                continue
            tried_combinations.add(attempt_key_with_media)
            attempt_num += 1

            # Build XML body
            if obj_type == 'PROG/P':
                creation_body = f'''<?xml version="1.0" encoding="UTF-8"?>
<{xml_element}:abapProgram xmlns:{xml_element}="{namespace}"
                      xmlns:adtcore="http://www.sap.com/adt/core"
                      adtcore:description="{description}"
                      adtcore:name="{name_upper}"
                      adtcore:responsible="{responsible_xml}"
                      adtcore:masterLanguage="{self.language}">
  <adtcore:packageRef adtcore:name="{package_upper}" adtcore:uri="{package_path}"/>
</{xml_element}:abapProgram>'''
            elif obj_type == 'PROG/I':
                creation_body = f'''<?xml version="1.0" encoding="UTF-8"?>
<{xml_element}:abapInclude xmlns:{xml_element}="{namespace}"
                      xmlns:adtcore="http://www.sap.com/adt/core"
                      adtcore:type="{obj_type}"
                      adtcore:description="{description}"
                      adtcore:name="{name_upper}"
                      adtcore:responsible="{responsible_xml}"
                      adtcore:masterLanguage="{self.language}">
  <adtcore:packageRef adtcore:name="{package_upper}" adtcore:uri="{package_path}"/>
</{xml_element}:abapInclude>'''
            elif obj_type == 'INTF/OI':
                # Interface
                creation_body = f'''<?xml version="1.0" encoding="UTF-8"?>
<{xml_element}:abapInterface xmlns:{xml_element}="{namespace}"
                            xmlns:adtcore="http://www.sap.com/adt/core"
                            adtcore:type="{obj_type}"
                            adtcore:description="{description}"
                            adtcore:name="{name_upper}"
                            adtcore:responsible="{responsible_xml}"
                            adtcore:masterLanguage="{self.language}">
  <adtcore:packageRef adtcore:name="{package_upper}" adtcore:uri="{package_path}"/>
</{xml_element}:abapInterface>'''
            else:
                # Class
                creation_body = f'''<?xml version="1.0" encoding="UTF-8"?>
<{xml_element}:abapClass xmlns:{xml_element}="{namespace}"
                            xmlns:adtcore="http://www.sap.com/adt/core"
                            adtcore:type="{obj_type}"
                            adtcore:description="{description}"
                            adtcore:name="{name_upper}"
                            adtcore:responsible="{responsible_xml}"
                            adtcore:masterLanguage="{self.language}">
  <adtcore:packageRef adtcore:name="{package_upper}" adtcore:uri="{package_path}"/>
</{xml_element}:abapClass>'''

            headers = self._get_headers(media_type, media_type)

            params = {}
            if transport:
                params['corrNr'] = transport

            response = self.session.post(
                f"{self.url}/sap/bc/adt/{object_path}",
                headers=headers,
                data=creation_body.encode('utf-8'),
                params=params,
                timeout=self.timeout_default
            )

            # 403 CSRF: the cached token can be stale server-side. Force-refresh
            # and retry this attempt ONCE with a new token before falling through
            # to the media-type/namespace retry queue.
            if response.status_code == 403 and 'CSRF' in response.text:
                self.fetch_csrf_token(force_refresh=True)
                headers = self._get_headers(media_type, media_type)
                response = self.session.post(
                    f"{self.url}/sap/bc/adt/{object_path}",
                    headers=headers,
                    data=creation_body.encode('utf-8'),
                    params=params,
                    timeout=self.timeout_default
                )

            # A 403 that is not about the CSRF token is SAP refusing THIS create (no
            # authorization, a request of the wrong kind for the package, a structure
            # package...). Another media type or namespace does not change that answer,
            # and every further attempt runs into the name lock this one left behind --
            # so what reached the user was "User X is currently editing <name>" for an
            # object that does not exist, while the reason sat in attempt 1. Measured on
            # NS4 2026-10-19: "Request ... is not a local request" and "Structure packages
            # cannot contain development objects" both came back as "currently editing".
            if response.status_code == 403:
                break

            if response.status_code in [200, 201]:
                # Success
                object_url = response.headers.get('Location', f'/sap/bc/adt/{object_path}/{adt_name(name)}')
                return {
                    'success': True,
                    'object_url': object_url,
                    'message': f'{xml_element.capitalize()} {name} created successfully'
                }

            # Check for media type error (415) - extract suggested type
            if response.status_code == 415:
                match = re.search(r'Supported Media Types: ([^\s<]+)', response.text)
                if match:
                    suggested_type = match.group(1)
                    new_key = f"{attempt_key}|{suggested_type}"
                    if new_key not in tried_combinations:
                        retry_queue.append((attempt_key, namespace, suggested_type, xml_element, object_path))

            # Check for namespace error (400) - extract suggested namespace
            if response.status_code == 400:
                # Look for namespace pattern in error
                match = re.search(r'\{([^\}]+)\}' + re.escape(xml_element) + r'[:\s]', response.text)
                if not match:
                    match = re.search(r'\{([^\}]+)\}', response.text)
                if match:
                    suggested_ns = match.group(1)
                    new_key = f"{attempt_key}_ns|{media_type}"
                    if new_key not in tried_combinations and suggested_ns != namespace:
                        retry_queue.append((new_key, suggested_ns, media_type, xml_element, object_path))

        # All retries exhausted
        raise SAPADTError(
            f"Failed to create {obj_type} after {attempt_num} attempts",
            status_code=response.status_code,
            response_text=response.text[:4000]
        )

    # NOTE: The old syntax_check() method has been removed because the SAP ADT
    # source endpoint does not support POST for syntax checking (returns 405).
    # Use syntax_check_via_activation() instead, which uses the activation
    # endpoint in pre-audit mode to perform syntax checks.

    def get_object_structure(self, object_url, version='active'):
        """Get object structure and metadata"""
        accept_types = [
            'application/vnd.sap.adt.oo.classes.v2+xml',
            'application/vnd.sap.adt.oo.classes.v4+xml',
            'application/vnd.sap.adt.core.v1+xml',
            'application/xml',
            '*/*'
        ]

        params = {'version': version}
        last_error = None

        for accept_type in accept_types:
            headers = self._get_headers(accept_type)
            response = self.session.get(
                f"{self.url}{object_url}",
                headers=headers,
                params=params,
                timeout=self.timeout_short
            )

            if response.status_code == 200:
                return response.text

            if response.status_code in (406, 415):
                last_error = response
                continue

            last_error = response
            break

        status = last_error.status_code if last_error is not None else 'N/A'
        text = last_error.text if last_error is not None else ''
        raise SAPADTError(
            f"Failed to get object structure",
            status_code=status if isinstance(status, int) else None,
            response_text=text[:500] if text else None
        )

    def user_transports(self, user=None, include_targets=False, modifiable_only=False):
        """Get transport requests from Transport Organizer

        Uses the /cts/transportrequests endpoint which returns all
        modifiable and released transports visible to the user.

        Args:
            user: Filter by owner (default: current user)
            include_targets: Include target system information
            modifiable_only: Return only modifiable transports (requestStatus=D)

        Tries multiple Accept headers to support different SAP system versions.
        Falls back through headers on 406 (Not Acceptable) responses.
        """
        # Ensure we have CSRF token
        if not self.csrf_token:
            self.fetch_csrf_token()

        # Try different Accept headers - different SAP systems support different types
        # Ordered by most common/standard first
        accept_types = [
            'application/vnd.sap.adt.transportorganizer.v1+xml',           # Most common
            'application/vnd.sap.adt.transportorganizer.trrequests.v1+xml', # Some systems
            'application/vnd.sap.adt.transportorganizertree.v1+xml',       # Older systems
            'application/vnd.sap.adt.transportorganizer.v2+xml',           # v2 API
            'application/vnd.sap.adt.transportorganizer.requests.v1+xml',  # Requests variant
            'application/vnd.sap.adt.transportorganizer.requests+xml',     # Requests no version
            'application/vnd.sap.adt.cts.transportrequests.v1+xml',        # CTS namespace
            'application/vnd.sap.adt.cts.transporttree.v1+xml',            # CTS tree variant
            'application/vnd.sap.adt.cts.transportorganizer.v1+xml',       # CTS organizer
            'application/vnd.sap.adt.core.v1+xml',                         # Generic ADT
            'application/xml',                                              # Fallback
            '*/*'                                                          # Last resort
        ]

        params = {}
        if user:
            params['user'] = user
        if include_targets:
            params['targets'] = 'true'
        if modifiable_only:
            # Use requestStatus parameter (not 'status') to filter modifiable transports
            # D = Modifiable, L = Modifiable Protected
            params['requestStatus'] = 'D'

        # v1.3.3: memoize the working Accept per session. Without this, every call
        # re-walks the list from the top — on systems where the first entries 406
        # that's 2+ wasted round-trips and 4 noise lines PER PUSH (the transport
        # tree is fetched twice per push: scatter check + transport resolution).
        cached_accept = getattr(self, '_tm_tree_accept', None)
        if cached_accept and cached_accept in accept_types:
            accept_types = [cached_accept] + [a for a in accept_types if a != cached_accept]

        last_error = None
        for i, accept_type in enumerate(accept_types):
            headers = self._get_headers(accept_type)

            response = self.session.get(
                f"{self.url}/sap/bc/adt/cts/transportrequests",
                headers=headers,
                params=params,
                timeout=self.timeout_short
            )

            if response.status_code == 200:
                if i > 0:  # Log only on first discovery; cached hits are silent
                    print(f"Note: Used fallback Accept header: {accept_type}")
                self._tm_tree_accept = accept_type
                return response.text

            last_error = (
                f"Failed to get transport requests "
                f"(Accept: {accept_type}): {response.status_code} - {response.text[:200]}"
            )

            # Log fallback attempts
            if response.status_code == 406 and i < len(accept_types) - 1:
                print(f"Transport endpoint rejected '{accept_type}', trying next header...")

            if response.status_code != 406:  # 406 = Not Acceptable, try next type
                break  # Non-406 error, don't retry

        raise SAPTransportError(last_error or "Failed to get transport requests: All Accept types rejected")

    def delete_transport(self, trkorr):
        """Delete a transport request: DELETE /sap/bc/adt/cts/transportrequests/<trkorr>.

        LOW-LEVEL: performs NO confirmation, ownership or status checks. The caller
        (sap_client.delete_transport / the CLI / the MCP tool) is responsible for the
        double-check confirmation gate and the own+modifiable safety pre-check. SAP also
        enforces server-side rules (only the owner may delete; released or non-empty
        requests are refused).

        Returns {success, status_code, message}; raises SAPTransportError on failure.
        """
        trkorr = (trkorr or '').upper()
        if not trkorr:
            raise ValueError("trkorr is required")
        url = f"{self.url}/sap/bc/adt/cts/transportrequests/{trkorr}"
        response = self._request_with_csrf_retry(
            'delete', url, headers=self._get_headers('application/xml'),
            timeout=self.timeout_default)
        if response.status_code in (200, 204):
            return {'success': True, 'status_code': response.status_code,
                    'message': f'Transport {trkorr} deleted'}
        raise SAPTransportError(
            f"Failed to delete transport {trkorr}: HTTP {response.status_code} - "
            f"{response.text[:300]}")

    def open_requests_from_table(self, user=None):
        """The user's modifiable workbench requests read from E070/E07T: the fallback for
        systems whose transport endpoint does not answer. Raises when SAP refuses."""
        owner = (user or self.user).upper().replace("'", "''")
        rows = self._table_rows(
            "SELECT r~trkorr, t~as4text, r~as4date, r~as4time\n"
            "FROM e070 AS r LEFT OUTER JOIN e07t AS t ON t~trkorr = r~trkorr\n"
            f"WHERE r~as4user = '{owner}' AND r~trstatus = 'D' AND r~trfunction = 'K'\n"
            "ORDER BY r~as4date DESCENDING, r~as4time DESCENDING", 200)
        return [{'number': r['TRKORR'], 'description': r.get('AS4TEXT', ''), 'status': 'D'}
                for r in rows if r.get('TRKORR')]

    @staticmethod
    def _xml_escape(text):
        """Escape special characters for XML attribute values."""
        return (str(text)
                .replace('&', '&amp;')
                .replace('<', '&lt;')
                .replace('>', '&gt;')
                .replace('"', '&quot;')
                .replace("'", '&apos;'))

    @staticmethod
    def _extract_transport_from_location(location):
        """Extract transport number from Location header.

        Location example: /sap/bc/adt/cts/transportrequests/KN4K902763
        Also handles trailing slashes, query strings, and absolute URLs.
        """
        if not location:
            return None
        from urllib.parse import urlparse
        parsed = urlparse(location)
        path = parsed.path.rstrip('/')
        candidate = path.split('/')[-1].upper() if path else ''
        if re.match(r'^[A-Z0-9]{10,}$', candidate):
            return candidate
        match = re.search(r'/transportrequests/([A-Z0-9]{10,})', location, re.IGNORECASE)
        if match:
            return match.group(1).upper()
        return None

    def create_transport(self, description, package_name=None, transport_layer=None,
                         request_type='K', task_type='S', target='', cts_project=''):
        """Create a new transport request (On-Premise and BTP Cloud).

        On-premise S/4HANA / NetWeaver uses a DIFFERENT endpoint+payload than BTP
        Cloud. Sending the BTP `tm:root useraction=newrequest` body to an on-prem
        system returns 400 "user action is not supported". So we branch:

        On-premise:
          POST /sap/bc/adt/cts/transports
          Content-Type: application/vnd.sap.as+xml; charset=UTF-8; dataname=com.sap.adt.CreateCorrectionRequest
          Accept: text/plain
          Body: asx:abap CreateCorrectionRequest (OPERATION=I, DEVCLASS, REQUEST_TEXT)
          200 -> body like "/com.sap.cts/object_record/FIDK901614"
          (a discovery-scoped CSRF token is rejected on /cts/* with 403 -> prefetch
           a CTS-context token first).

        BTP Cloud Public Edition:
          POST /sap/bc/adt/cts/transportrequests with tm:root useraction=newrequest;
          HTTP 406 = SUCCESS, transport number in Location header.
        """
        if self._is_btp_cloud_url():
            return self._create_transport_modern(description, request_type, task_type, target, cts_project)
        # On-prem: prefer the MODERN tm:root endpoint (/sap/bc/adt/cts/transportrequests) —
        # the path the live ADT handler uses. Confirmed from SAP source on INDEX S/4HANA
        # (2026-06-09): CL_CTS_ADT_TM_RES_COLL_CONT->post -> create_new_transport_req parses a
        # tm:root body (request_data-desc/type/target/cts_project + tasks) with Content-Type
        # if_cts_adt_tm_constants=>co_sap_tm_content_type =
        # 'application/vnd.sap.adt.transportorganizer.v1+xml' — exactly what
        # _create_transport_modern sends.
        #
        # The LEGACY asx:abap CreateCorrectionRequest POST to /sap/bc/adt/cts/transports
        # CREATES the request server-side but returns HTTP 500 WITHOUT a parseable number on
        # this stack — so calling it first left a STRAY transport on every attempt. We must
        # NOT call it first. Try modern first; fall back to the legacy endpoint only if the
        # modern one is genuinely unavailable on an older stack (404/405/501).
        try:
            return self._create_transport_modern(description, request_type, task_type, target, cts_project)
        except SAPTransportError as e:
            if getattr(e, 'status_code', None) in (404, 405, 501):
                if self.debug_enabled:
                    self._debug(f"[DEBUG] create_transport - modern tm:root variant {e.status_code}, trying legacy asx variant")
                return self._create_transport_onprem(description, package_name)
            raise

    def _post_new_transport(self, url, headers, body):
        """POST that creates a request; a lost answer is said, never sent again."""
        from urllib3.exceptions import ProtocolError
        try:
            return self._request_with_csrf_retry('post', url, headers=headers, data=body.encode('utf-8'))
        except requests.exceptions.RequestException as exc:
            cause = exc.args[0] if exc.args else None
            if isinstance(exc, requests.exceptions.ReadTimeout) or isinstance(cause, ProtocolError):
                lost = SAPConnectionError(
                    "The connection was lost while SAP was creating the transport request, so the "
                    "request MAY exist. Look with adt_list_transports before creating another one.",
                    url=self.url)
                lost.maybe_done = True
                raise lost from exc
            raise

    def _create_transport_onprem(self, description, package_name=None):
        """On-premise transport creation via /sap/bc/adt/cts/transports."""
        url = f"{self.url}/sap/bc/adt/cts/transports"
        # CTS-context CSRF prefetch: a token scoped to /discovery is rejected on
        # /cts/* with a misleading 403 "CSRF token validation failed".
        try:
            fh = self._get_headers(accept_type='*/*')
            fh['X-CSRF-Token'] = 'Fetch'
            fr = self.session.get(url, headers=fh, timeout=self.timeout_short)
            tok = fr.headers.get('X-CSRF-Token')
            if tok and tok.lower() not in ('fetch', 'required'):
                self.csrf_token = tok
        except Exception as e:
            if self.debug_enabled:
                self._debug(f"[DEBUG] _create_transport_onprem - CSRF prefetch failed: {str(e)[:120]}")

        devclass = self._xml_escape((package_name or '').upper())
        req_text = self._xml_escape(description)
        body = (
            '<?xml version="1.0" encoding="UTF-8"?>'
            '<asx:abap xmlns:asx="http://www.sap.com/abapxml" version="1.0"><asx:values><DATA>'
            '<OPERATION>I</OPERATION>'
            f'<DEVCLASS>{devclass}</DEVCLASS>'
            f'<REQUEST_TEXT>{req_text}</REQUEST_TEXT>'
            '</DATA></asx:values></asx:abap>'
        )
        headers = self._get_headers()
        headers['Content-Type'] = ('application/vnd.sap.as+xml; charset=UTF-8; '
                                   'dataname=com.sap.adt.CreateCorrectionRequest')
        headers['Accept'] = 'text/plain'
        response = self._post_new_transport(url, headers, body)
        if response.status_code in (200, 201):
            trkorr = self._extract_transport_from_location(response.headers.get('Location', ''))
            if not trkorr:
                m = re.search(r'([A-Z0-9]{3}K[0-9]{6})', response.text or '')
                trkorr = m.group(1) if m else None
            if trkorr:
                return {'success': True, 'transport': trkorr,
                        'message': f'Transport {trkorr} created successfully'}
            return {'success': True, 'response': response.text}
        raise SAPTransportError(
            'Failed to create transport (on-prem variant)',
            status_code=response.status_code,
            response_text=(response.text or '')[:500],
        )

    def _create_transport_modern(self, description, request_type='K', task_type='S', target='',
                                 cts_project=''):
        """Transport creation via the MODERN tm:root endpoint /cts/transportrequests.

        Not BTP-specific despite the old name: this is the path the live ADT
        handler takes on-prem too (CL_CTS_ADT_TM_RES_COLL_CONT->post). The
        legacy asx:abap variant is _create_transport_onprem, tried only when
        this one is genuinely absent (404/405/501).
        """
        desc_escaped = self._xml_escape(description)
        target_escaped = self._xml_escape(target)
        # A CTS project is mandatory on some customer systems; without it SAP refuses the
        # request. Idea from vibing-steampunk (MIT): the same tm:cts_project attribute.
        project_escaped = self._xml_escape((cts_project or '').upper())

        transport_body = (
            '<?xml version="1.0" encoding="UTF-8"?>\n'
            '<tm:root xmlns:tm="http://www.sap.com/cts/adt/tm"'
            ' tm:useraction="newrequest">\n'
            f'  <tm:request tm:desc="{desc_escaped}"'
            f' tm:type="{request_type}"'
            f' tm:target="{target_escaped}"'
            f' tm:cts_project="{project_escaped}">\n'
            f'    <tm:task tm:desc="{desc_escaped}" tm:type="{task_type}"/>\n'
            '  </tm:request>\n'
            '</tm:root>'
        )

        # A read first: it may be repeated, so a connection SAP closed while idle is replaced
        # here and not under the POST, which is sent once (2026-12-23).
        self.fetch_csrf_token(force_refresh=True)
        headers = self._get_headers(
            'application/vnd.sap.adt.transportrequests.v1+xml',
            'application/vnd.sap.adt.transportorganizer.v1+xml'
        )

        response = self._post_new_transport(
            f"{self.url}/sap/bc/adt/cts/transportrequests", headers, transport_body)

        location = response.headers.get('Location', '')

        if response.status_code in (200, 201):
            trkorr = self._extract_transport_from_location(location)
            if not trkorr:
                match = re.search(r'<tm:number[^>]*>([^<]+)</tm:number>', response.text)
                if match:
                    trkorr = match.group(1)
            if trkorr:
                return {'success': True, 'transport': trkorr,
                        'message': f'Transport {trkorr} created successfully'}
            return {'success': True, 'response': response.text}

        elif response.status_code == 406:
            # 406 = SUCCESS with the transport number in the Location header. NOT a
            # BTP-only behaviour: NS4, an on-prem 816 stack, answers 406 here too, and
            # labelling it '(BTP Cloud)' told consultants their on-prem system was
            # something it is not. The status describes the ENDPOINT's reply, not the
            # kind of system.
            trkorr = self._extract_transport_from_location(location)
            if trkorr:
                return {'success': True, 'transport': trkorr,
                        'message': f'Transport {trkorr} created successfully'}
            raise SAPTransportError(
                'Transport creation returned HTTP 406 (which this endpoint uses for '
                'success) but no transport number was in the Location header: '
                f'"{location}"',
                status_code=406,
                response_text=response.text[:4000]
            )

        else:
            raise SAPTransportError(
                'Failed to create transport',
                status_code=response.status_code,
                response_text=response.text[:4000]
            )

    def add_transport_task(self, transport, user):
        """Open a task for `user` under an existing request (SE09 / Eclipse "Add User").

        POST /sap/bc/adt/cts/transportrequests/<request>/tasks with a tm:root body,
        useraction="newtask" and tm:targetuser. The same call the Eclipse Transport
        Organizer makes. SAP itself decides whether the logon user may add a task to
        this request (S_TRANSPRT); a refusal comes back as an HTTP error and is raised
        as SAPTransportError with SAP's text, never worked around.

        Returns {'success': True, 'response': <body>}; the caller reads E070 to name
        the new task.
        """
        trkorr = self._xml_escape((transport or '').strip().upper())
        target_user = self._xml_escape((user or '').strip().upper())
        body = (
            '<?xml version="1.0" encoding="UTF-8"?>'
            '<tm:root xmlns:tm="http://www.sap.com/cts/adt/tm"'
            f' tm:number="{trkorr}" tm:targetuser="{target_user}"'
            ' tm:useraction="newtask"/>'
        )
        headers = self._get_headers('application/*', 'text/plain')
        response = self._request_with_csrf_retry(
            'post', f"{self.url}/sap/bc/adt/cts/transportrequests/{trkorr}/tasks",
            headers=headers, data=body.encode('utf-8'))
        if response.status_code in (200, 201, 204):
            return {'success': True, 'response': (response.text or '')[:4000]}
        raise SAPTransportError(
            f'Failed to add a task for {target_user} to {trkorr}',
            status_code=response.status_code,
            response_text=(response.text or '')[:4000],
        )

    def table_contents(self, table_name, row_number=100, decode=False, sql_query=None, row_limit=None):
        """Get contents of a database table

        Args:
            table_name: Table name
            row_number: Maximum rows to return (primary parameter name)
            decode: Whether to decode response
            sql_query: Optional SQL query
            row_limit: Alias for row_number (for compatibility)
        """
        # Support both row_number and row_limit parameter names
        if row_limit is not None:
            row_number = row_limit

        headers = self._get_headers('application/xml')

        params = {
            'rowNumber': row_number
        }

        if decode:
            params['decode'] = 'true'

        if sql_query:
            params['sqlQuery'] = sql_query

        response = self.session.get(
            f"{self.url}/sap/bc/adt/datapreview/freestyle/{adt_name(table_name, upper=True)}",
            headers=headers,
            params=params,
            timeout=self.timeout_default
        )

        if response.status_code == 200:
            return response.text
        else:
            raise SAPADTError(
                f"Failed to get table contents",
                status_code=response.status_code,
                response_text=response.text[:4000]
            )

    def run_query(self, sql_query, row_number=100, decode=False):
        """Execute SQL query on SAP database

        IMPORTANT: Query should be plain SELECT without 'UP TO' clause.
        Use row_number parameter to limit results instead.
        """
        # Use correct Accept header for freestyle data preview
        headers = self._get_headers('application/vnd.sap.adt.datapreview.table.v1+xml')
        headers['Content-Type'] = 'text/plain'

        # Send query as plain text (not XML!)
        # Remove 'UP TO X ROWS' if present - use rowNumber parameter instead
        clean_query = sql_query.strip()
        # SAP cuts each line of the statement at 255 characters and reports the
        # leftover as an unknown column (NS4, 2026-11-19): break long lines ourselves.
        try:
            from abap_lines import wrap_sql
            clean_query = wrap_sql(clean_query)
        except ValueError as exc:
            raise SAPValidationError(str(exc), endpoint='datapreview/freestyle') from exc

        params = {'rowNumber': row_number}
        if decode:
            params['decode'] = 'true'

        # Outside the stateful context. Data preview generates a temporary subroutine
        # pool per query, and an internal session holds at most 36: on the engine's
        # long-lived stateful session the 37th query dumped GENERATE_SUBPOOL_DIR_FULL
        # (CL_ADT_DP_ABSTRACT_SQL_HANDLER, NS4 2026-11-11). A query needs no lock or
        # transport, so it runs on a side session whose every request is its own.
        response = self._stateless_request(
            'post', f"{self.url}/sap/bc/adt/datapreview/freestyle",
            headers=headers,
            data=clean_query.encode('utf-8'),
            params=params,
        )

        if response.status_code == 200:
            return response.text
        else:
            raise SAPADTError(
                f"Failed to run query",
                status_code=response.status_code,
                response_text=response.text[:4000]
            )

    def delete_object(self, object_url, lock_handle, transport=None):
        """Delete an ABAP object.

        Bug 18b: INDEX (and other CL4/S4 systems) reject the `X-sap-adt-lockHandle`
        header form with HTTP 423 — the lockHandle must be passed as a URL query
        parameter (mirroring `unlock_object()`). Try the query-param approach first,
        then fall back to the header-based variants for older SAP releases.
        """
        from urllib.parse import quote

        if self.debug_enabled:
            self._debug(f"[DEBUG] delete_object - URL: {object_url}, lock_handle: {lock_handle[:50] if lock_handle else 'None'}..., transport: {transport}")

        has_lock = bool(lock_handle) and lock_handle != 'NO_LOCK_SUPPORT'

        def try_delete(lock_as_param: bool, lock_as_header: bool, corr_as_param: bool):
            headers = self._get_headers()
            params = {}

            if lock_as_header and has_lock:
                headers['X-sap-adt-lockHandle'] = lock_handle
            if lock_as_param and has_lock:
                params['lockHandle'] = quote(lock_handle)
            if corr_as_param and transport:
                params['corrNr'] = transport

            if self.debug_enabled:
                self._debug(
                    f"[DEBUG] delete_object attempt - lock_as_param: {lock_as_param}, "
                    f"lock_as_header: {lock_as_header}, corr_as_param: {corr_as_param}, corrNr: {transport}"
                )

            response = self._request_with_csrf_retry(
                'delete', f"{self.url}{object_url}",
                headers=headers,
                params=params,
                timeout=self.timeout_short,
            )

            if self.debug_enabled:
                self._debug(f"[DEBUG] delete_object response - status: {response.status_code}, text: {response.text[:4000]}")

            return response

        # Approach tuple: (lock_as_param, lock_as_header, corr_as_param, description)
        # Query-param lockHandle goes first — matches unlock_object() and works on
        # INDEX (HTTP 423 with header-only form on that system).
        delete_approaches = [
            (True,  False, True,  'lockHandle query + corrNr query'),
            (True,  False, False, 'lockHandle query only'),
            (False, True,  False, 'lock header only (legacy)'),
            (False, False, True,  'corrNr query only'),
            (False, True,  True,  'lock header + corrNr query (legacy)'),
        ]
        if not has_lock:
            # NO_LOCK_SUPPORT or missing lock_handle: don't send any lockHandle variant
            delete_approaches = [(False, False, cp, desc) for (_, _, cp, desc) in delete_approaches]
            delete_approaches.insert(0, (False, False, False, 'no lock, no transport'))
        if not transport:
            delete_approaches = [(lp, lh, cp, desc) for (lp, lh, cp, desc) in delete_approaches if not cp]
        # Deduplicate while preserving order (happens after filtering above)
        seen = set()
        delete_approaches = [a for a in delete_approaches if not (a[:3] in seen or seen.add(a[:3]))]

        if self.debug_enabled:
            self._debug(f"[DEBUG] delete_object - will try {len(delete_approaches)} approaches")

        last_response = None
        for lock_as_param, lock_as_header, corr_as_param, desc in delete_approaches:
            if self.debug_enabled:
                self._debug(f"[DEBUG] delete_object - trying approach: {desc}")
            response = try_delete(lock_as_param, lock_as_header, corr_as_param)
            last_response = response
            if response.status_code in [200, 204]:
                if self.debug_enabled:
                    self._debug(f"[DEBUG] delete_object - success with approach: {desc}")
                return {'success': True, 'message': 'Object deleted successfully'}

        # `is not None`, NOT a truth test. requests.Response.__bool__ returns
        # self.ok, so a 400 is FALSY -- and this loop only gets here when every
        # attempt failed, which is exactly when the response is falsy. Both lines
        # therefore threw away a perfectly good response and reported 'unknown' /
        # 'no response'. SAP's own sentence was present five times over and
        # printed none of them. See PROPOSAL.md fault 1.
        status = last_response.status_code if last_response is not None else 'unknown'
        text = last_response.text if last_response is not None else 'no response'
        if self.debug_enabled:
            self._debug(f"[DEBUG] delete_object - all approaches failed, final status: {status}")

        if lock_handle == 'NO_LOCK_SUPPORT' and status in [400, 403]:
            raise SAPLockError(
                f"Failed to delete object: {status}. "
                "This SAP system requires a lock handle for deletion, but the lock endpoint is not supported.",
                status_code=status,
                response_text=text[:500] if text else None
            )
        # Put the cause IN the message. status_code and response_text were only ever
        # attributes, so every layer that reads str(exc) -- which is all of them --
        # reported "Failed to delete object" and nothing else. SAP's own sentence
        # ("...is still used by...", "...contains locked objects") lives in the body.
        detail = ''
        if text and text != 'no response':
            m = re.search(r'<message[^>]*>(.*?)</message>', text, re.S)
            detail = (m.group(1) if m else text).strip()
            detail = re.sub(r'\s+', ' ', detail)[:300]
        if last_response is None:
            # Genuinely no response: no attempt was made at all. Rare -- and NOT the
            # case that used to land here. Before the `is not None` fix above, every
            # failed delete fell into this shape and was blamed on session state; the
            # attempts had in fact reached SAP and been refused. Kept for the real case,
            # worded so it no longer claims to know why.
            raise SAPADTError(
                "Failed to delete object: no attempt reached SAP (no HTTP response, "
                "and no approach was tried). Cause unknown - check the debug log for "
                "which approaches were built.",
                status_code=None, response_text=None
            )
        raise SAPADTError(
            f"Failed to delete object (HTTP {status})" + (f": {detail}" if detail else ""),
            status_code=status if isinstance(status, int) else None,
            response_text=text[:500] if text else None
        )

    # ===== DDIC Object Creation Methods =====

    def create_dataelement(self, name, domain_name, description, package_name,
                          short_label=None, medium_label=None, long_label=None,
                          heading_label=None, transport=None):
        """Create a data element

        Args:
            name: Data element name (e.g., 'ZAI_E_MODEL')
            domain_name: Domain name (e.g., 'CHAR200')
            description: Description text
            package_name: Package name
            short_label: Short field label (max 10 chars, default: description[:10])
            medium_label: Medium field label (max 20 chars, default: description[:20])
            long_label: Long field label (max 40 chars, default: description[:40])
            heading_label: Heading label (max 55 chars, default: description[:55])
            transport: Transport request number

        Returns:
            dict with success status and object URL
        """
        # Ensure we have CSRF token
        if not self.csrf_token:
            self.fetch_csrf_token()

        # Default labels from description
        short_label = short_label or description[:10]
        medium_label = medium_label or description[:20]
        long_label = long_label or description[:40]
        heading_label = heading_label or description[:55]

        # Build XML body.
        #
        # THIS CREATE PRODUCES A SHELL, NOT A FINISHED DATA ELEMENT. Measured on
        # NS4/NR4, 2026-08-11: the endpoint returns 201 for several different body
        # shapes and stores NONE of the content. Reading the object back afterwards
        # shows <dtel:typeName/> and empty labels, and activation then fails with
        # "No domain or data type was defined".
        #
        # It is the same two-step SAP already imposes on message classes (see
        # adt_message_class: create drops the messages, a separate write puts them
        # in). A data element needs the same treatment -- create, then lock/PUT the
        # real content in the READ representation, then activate. That write step
        # is not implemented here yet, so callers of this method get an object that
        # exists and cannot be activated.
        #
        # Do not "fix" this by reshaping the body. Three variants were tried
        # against the live endpoint (flat typeKind/typeName, flat plus a dataType
        # leaf, and the wrapper form) -- all three returned 201 and all three
        # stored nothing. The read representation is NOT the create representation:
        # posting the read shape (blue:wbobj / adt/dictionary/dataelements) is
        # rejected outright with "System expected the element
        # '{http://www.sap.com/wbobj/dictionary/dtel}wbobj'".
        dtel_xml = f'''<?xml version="1.0" encoding="UTF-8"?>
<dtel:wbobj adtcore:name="{name.upper()}"
            adtcore:type="DTEL/DE"
            adtcore:description="{self._xml_escape(description)}"
            adtcore:masterLanguage="{self.language}"
            xmlns:dtel="http://www.sap.com/wbobj/dictionary/dtel"
            xmlns:adtcore="http://www.sap.com/adt/core">
  <adtcore:packageRef adtcore:uri="/sap/bc/adt/packages/{adt_name(package_name)}"
                      adtcore:type="DEVC/K"
                      adtcore:name="{package_name.upper()}"/>
  <dtel:dataType>
    <dtel:typeKind>domain</dtel:typeKind>
    <dtel:typeName>{domain_name.upper()}</dtel:typeName>
  </dtel:dataType>
  <dtel:shortFieldLabel>{self._xml_escape(short_label)}</dtel:shortFieldLabel>
  <dtel:shortFieldLength>{len(short_label)}</dtel:shortFieldLength>
  <dtel:shortFieldMaxLength>10</dtel:shortFieldMaxLength>
  <dtel:mediumFieldLabel>{self._xml_escape(medium_label)}</dtel:mediumFieldLabel>
  <dtel:mediumFieldLength>{len(medium_label)}</dtel:mediumFieldLength>
  <dtel:mediumFieldMaxLength>20</dtel:mediumFieldMaxLength>
  <dtel:longFieldLabel>{self._xml_escape(long_label)}</dtel:longFieldLabel>
  <dtel:longFieldLength>{len(long_label)}</dtel:longFieldLength>
  <dtel:longFieldMaxLength>40</dtel:longFieldMaxLength>
  <dtel:headingFieldLabel>{self._xml_escape(heading_label)}</dtel:headingFieldLabel>
  <dtel:headingFieldLength>{len(heading_label)}</dtel:headingFieldLength>
  <dtel:headingFieldMaxLength>55</dtel:headingFieldMaxLength>
  <dtel:searchHelp/>
  <dtel:searchHelpParameter/>
  <dtel:setGetParameter/>
  <dtel:defaultComponentName/>
  <dtel:deactivateInputHistory>false</dtel:deactivateInputHistory>
  <dtel:changeDocument>false</dtel:changeDocument>
  <dtel:leftToRightDirection>false</dtel:leftToRightDirection>
  <dtel:deactivateBIDIFiltering>false</dtel:deactivateBIDIFiltering>
</dtel:wbobj>'''

        params = {}
        if transport:
            params['corrNr'] = transport

        def do_request():
            # Rebuild headers inside the closure so CSRF-refresh retries pick up
            # the fresh token (see fetch_csrf_token force_refresh path).
            headers = self._get_headers(
                'application/vnd.sap.adt.dataelements.v2+xml',
                'application/vnd.sap.adt.dataelements.v2+xml'
            )
            return self.session.post(
                f"{self.url}/sap/bc/adt/ddic/dataelements",
                headers=headers,
                data=dtel_xml.encode('utf-8'),
                params=params,
                timeout=self.timeout_default
            )

        response = self._retry_request(do_request, f'Create data element {name}')

        if response.status_code in [200, 201]:
            object_url = response.headers.get('Location', f'/sap/bc/adt/ddic/dataelements/{adt_name(name)}')
            return {
                'success': True,
                'object_url': object_url,
                'message': f'Data element {name} created successfully'
            }
        if response.status_code == 405 and 'AlreadyExists' in response.text:
            object_url = f'/sap/bc/adt/ddic/dataelements/{adt_name(name)}'
            return {
                'success': True,
                'object_url': object_url,
                'message': f'Data element {name} already exists'
            }
        raise SAPADTError(
            f"Failed to create data element {name}",
            status_code=response.status_code,
            response_text=response.text,
            endpoint='/sap/bc/adt/ddic/dataelements'
        )

    # Validation Helpers
    def _validate_object_name(self, name, object_type='Object'):
        """Validate object name follows SAP naming conventions

        Args:
            name: Object name to validate
            object_type: Type description for error message

        Raises:
            SAPValidationError: If name is invalid
        """
        if not name:
            raise SAPValidationError(
                f"{object_type} name cannot be empty",
                field='name'
            )

        if not isinstance(name, str):
            raise SAPValidationError(
                f"{object_type} name must be a string",
                field='name',
                value=type(name).__name__
            )

        # Check length (SAP names max 30 chars for most objects)
        if len(name) > 30:
            raise SAPValidationError(
                f"{object_type} name too long (max 30 characters): {len(name)}",
                field='name',
                value=name
            )

        # Check for invalid characters. A /NAMESPACE/ prefix is part of a valid SAP name
        # (2026-12-10: the NTT library's /ITETR/ classes could not have a local-types
        # include written); whether this connection may WRITE that namespace is the
        # guardrails' decision, not this format check's.

        if not re.match(r'^(/[A-Z0-9_]{1,8}/)?[A-Z][A-Z0-9_]*$', name):
            raise SAPValidationError(
                f"{object_type} name must start with letter (after an optional /NAMESPACE/) and contain only A-Z, 0-9, underscore: {name}",
                field='name',
                value=name
            )

    def _validate_package_name(self, package_name):
        """Validate package name exists and is properly formatted

        Args:
            package_name: Package name

        Raises:
            SAPValidationError: If package name is invalid
        """
        if not package_name:
            raise SAPValidationError(
                "Package name is required",
                field='package'
            )

        if len(package_name) > 30:
            raise SAPValidationError(
                f"Package name too long (max 30 characters): {len(package_name)}",
                field='package',
                value=package_name
            )

    def _validate_transport(self, transport):
        """Validate transport request number format

        Args:
            transport: Transport request number

        Raises:
            SAPValidationError: If transport format is invalid
        """
        if transport and not isinstance(transport, str):
            raise SAPValidationError(
                "Transport must be a string",
                field='transport'
            )

    def _validate_datatype(self, datatype, length=None, decimals=None):
        """Validate DDIC datatype parameters

        Args:
            datatype: Data type (CHAR, NUMC, INT4, etc.)
            length: Field length
            decimals: Number of decimal places

        Raises:
            SAPValidationError: If parameters are invalid
        """
        valid_types = ['CHAR', 'NUMC', 'INT4', 'INT8', 'INT1', 'INT2', 'CURR', 'QUAN', 'FLTP', 'DATS', 'TIMS', 'ACCP', 'RAW', 'CLNT', 'LANG', 'LCHR', 'STRG', 'DEC', 'D16D34', 'D34D34S', 'DF16_DEC', 'DF34_DEC']
        datatype_upper = datatype.upper() if datatype else ''

        if datatype_upper not in valid_types:
            raise SAPValidationError(
                f"Invalid datatype: {datatype}. Valid types: {', '.join(valid_types[:10])}...",
                field='datatype',
                value=datatype
            )

        # Type-specific validation
        if datatype_upper in ['CHAR', 'NUMC', 'RAW', 'LCHR']:
            if not length or length <= 0:
                raise SAPValidationError(
                    f"Length must be positive for {datatype}",
                    field='length',
                    value=length
                )
            if length > 1333:
                raise SAPValidationError(
                    f"Length too long for {datatype} (max 1333): {length}",
                    field='length',
                    value=length
                )

        if datatype_upper in ['CURR', 'QUAN', 'DEC']:
            if decimals is not None and decimals < 0:
                raise SAPValidationError(
                    f"Decimals cannot be negative: {decimals}",
                    field='decimals',
                    value=decimals
                )

    # A domain's OUTPUT length is not its input length: it is how many characters
    # the value occupies on screen, including the sign, the decimal point and the
    # thousands separators. Writing the input length instead produces an
    # activation warning ("Output length (15) is less than the calculated output
    # length (19)") and silently truncates values in ALV and dynpro -- worst on
    # QUAN/CURR, which is exactly where a wrong figure matters.
    #
    # Table from the NTT ARC-1 DDIC playbook, confirmed against a live domain
    # (NR4: INT4 length 10 -> output length 11, while this method was writing 10).
    _DOMA_OUTPUT_LEN = {'INT1': 4, 'INT2': 6, 'INT4': 11, 'INT8': 20}
    _DOMA_OUTPUT_PLUS4 = {'DEC', 'QUAN', 'CURR'}

    @classmethod
    def default_output_length(cls, datatype, length):
        """Screen width for a domain type. Unknown types keep the input length."""
        dt = (datatype or '').upper()
        if dt in cls._DOMA_OUTPUT_LEN:
            return cls._DOMA_OUTPUT_LEN[dt]
        if dt in cls._DOMA_OUTPUT_PLUS4:
            return int(length) + 4
        return int(length)

    def create_domain(self, name, datatype, length, description, package_name,
                     decimals=0, lowercase=False, fixed_values=None, transport=None,
                     output_length=None):
        """Create a domain

        Args:
            name: Domain name (e.g., 'ZAI_D_MODEL')
            datatype: Data type (e.g., 'CHAR', 'NUMC', 'INT4')
            length: Length (e.g., 200 for CHAR200)
            description: Description text
            package_name: Package name
            decimals: Number of decimal places (default: 0)
            lowercase: Allow lowercase (default: False)
            fixed_values: List of dicts with 'value' and 'text' keys, e.g.:
                         [{'value': 'A', 'text': 'Option A'}, {'value': 'B', 'text': 'Option B'}]
            transport: Transport request number

        Returns:
            dict with success status and object URL

        Raises:
            SAPValidationError: If parameters are invalid
            SAPConnectionError: If connection fails
            SAPADTError: If SAP API returns error
        """
        # Validate inputs
        self._validate_object_name(name, 'Domain')
        self._validate_package_name(package_name)
        self._validate_datatype(datatype, length, decimals)
        self._validate_transport(transport)

        # Ensure we have CSRF token
        if not self.csrf_token:
            self.fetch_csrf_token()

        # Format length and decimals with leading zeros
        length_str = str(length).zfill(6)
        decimals_str = str(decimals).zfill(6)

        # Build fixed values XML
        fix_values_xml = ''
        if fixed_values:
            fix_values_xml = '<doma:fixValues>'
            for idx, fv in enumerate(fixed_values, start=1):
                # Escaped like every other text this file writes into ADT XML
                # (self._xml_escape, used since :4144). Without it a value text
                # carrying & or < -- ordinary in a description -- produces XML SAP
                # rejects, and the failure names the payload, not the character.
                value = self._xml_escape(fv.get('value', ''))
                text = self._xml_escape(fv.get('text', fv.get('value', '')))
                fix_values_xml += f'''<doma:fixValue>
      <doma:position>{str(idx).zfill(4)}</doma:position>
      <doma:low>{value}</doma:low>
      <doma:high/>
      <doma:text>{text}</doma:text>
    </doma:fixValue>'''
            fix_values_xml += '</doma:fixValues>'
        else:
            fix_values_xml = '<doma:fixValues/>'

        # Caller's value wins; otherwise derive it. Never reuse length_str here.
        out_len = (int(output_length) if output_length
                   else self.default_output_length(datatype, length))
        out_len_str = str(out_len).zfill(6)

        # Build XML body
        domain_xml = f'''<?xml version="1.0" encoding="UTF-8"?>
<doma:domain adtcore:name="{name.upper()}"
             adtcore:type="DOMA/DD"
             adtcore:description="{self._xml_escape(description)}"
             adtcore:masterLanguage="{self.language}"
             xmlns:doma="http://www.sap.com/dictionary/domain"
             xmlns:adtcore="http://www.sap.com/adt/core">
  <adtcore:packageRef adtcore:uri="/sap/bc/adt/packages/{adt_name(package_name)}"
                      adtcore:type="DEVC/K"
                      adtcore:name="{package_name.upper()}"/>
  <doma:content>
    <doma:typeInformation>
      <doma:datatype>{datatype.upper()}</doma:datatype>
      <doma:length>{length_str}</doma:length>
      <doma:decimals>{decimals_str}</doma:decimals>
    </doma:typeInformation>
    <doma:outputInformation>
      <doma:length>{out_len_str}</doma:length>
      <doma:style>00</doma:style>
      <doma:conversionExit/>
      <doma:signExists>false</doma:signExists>
      <doma:lowercase>{"true" if lowercase else "false"}</doma:lowercase>
      <doma:ampmFormat>false</doma:ampmFormat>
    </doma:outputInformation>
    <doma:valueInformation>
      <doma:valueTableRef/>
      <doma:appendExists>false</doma:appendExists>
      {fix_values_xml}
    </doma:valueInformation>
  </doma:content>
</doma:domain>'''

        params = {}
        if transport:
            params['corrNr'] = transport

        # Use retry logic for the POST request
        def do_request():
            # Rebuild headers inside the closure so CSRF-refresh retries pick up
            # the fresh token.
            headers = self._get_headers(
                'application/vnd.sap.adt.domains.v2+xml',
                'application/vnd.sap.adt.domains.v2+xml'
            )
            return self.session.post(
                f"{self.url}/sap/bc/adt/ddic/domains",
                headers=headers,
                data=domain_xml.encode('utf-8'),
                params=params,
                timeout=self.timeout_default
            )

        response = self._retry_request(do_request, f'Create domain {name}')

        if response.status_code in [200, 201]:
            object_url = response.headers.get('Location', f'/sap/bc/adt/ddic/domains/{adt_name(name)}')
            return {
                'success': True,
                'object_url': object_url,
                'message': f'Domain {name} created successfully'
            }
        if response.status_code == 405 and 'AlreadyExists' in response.text:
            object_url = f'/sap/bc/adt/ddic/domains/{adt_name(name)}'
            return {
                'success': True,
                'object_url': object_url,
                'message': f'Domain {name} already exists'
            }
        else:
            raise SAPADTError(
                f"Failed to create domain {name}",
                status_code=response.status_code,
                response_text=response.text,
                endpoint='/sap/bc/adt/ddic/domains'
            )

    def _validate_structure_fields(self, fields):
        """Validate structure field definitions

        Args:
            fields: List of field definitions

        Raises:
            SAPValidationError: If fields are invalid
        """
        if not fields or not isinstance(fields, list):
            raise SAPValidationError(
                "Fields must be a non-empty list",
                field='fields'
            )

        for idx, field in enumerate(fields):
            if 'name' not in field:
                raise SAPValidationError(
                    f"Field at index {idx} missing 'name' attribute",
                    field='fields'
                )
            if 'type' not in field:
                raise SAPValidationError(
                    f"Field '{field.get('name')}' missing 'type' attribute",
                    field='fields'
                )

    def create_structure(self, name, fields, description, package_name, transport=None):
        """Create a structure (INTTAB) using blue source format

        Args:
            name: Structure name (e.g., 'ZAI_S_CUSTOMER')
            fields: List of field definitions. Each field is a dict with:
                - 'name': Field name
                - 'type': ABAP type (e.g., 'char10', 'numc8', 'ZAI_E_STATUS' for data elements)
                - 'description': Field description (optional, used for comments)
            description: Structure description text
            package_name: Package name
            transport: Transport request number

        Returns:
            dict with success status and object URL

        Raises:
            SAPValidationError: If parameters are invalid
            SAPConnectionError: If connection fails
            SAPADTError: If SAP API returns error

        Examples:
            # Simple structure with predefined types
            create_structure('ZAI_S_TEST', [
                {'name': 'FIELD1', 'type': 'char10'},
                {'name': 'FIELD2', 'type': 'numc8'}
            ], 'Test structure', 'ZAI')

            # Structure with data elements
            create_structure('ZAI_S_STATUS', [
                {'name': 'STATUS', 'type': 'ZAI_E_STATUS'}
            ], 'Status info', 'ZAI')
        """
        # Validate inputs
        self._validate_object_name(name, 'Structure')
        self._validate_package_name(package_name)
        self._validate_structure_fields(fields)
        self._validate_transport(transport)

        # Ensure we have CSRF token
        if not self.csrf_token:
            self.fetch_csrf_token()

        # Build field definitions (ABAP structure syntax)
        field_lines = []
        for field in fields:
            field_name = field.get('name', '')
            field_type = field.get('type', 'char10')
            field_desc = field.get('description', '')

            # Add comment if description provided
            if field_desc:
                field_lines.append(f'  "// {field_desc}')
            field_lines.append(f'  {field_name}: {field_type};')

        fields_source = '\n'.join(field_lines)

        # Build XML with blueSource format
        structure_xml = f'''<?xml version="1.0" encoding="UTF-8"?>
<blue:blueSource xmlns:blue="http://www.sap.com/wbobj/blue"
                  xmlns:adtcore="http://www.sap.com/adt/core"
                  adtcore:name="{name.upper()}"
                  adtcore:description="{self._xml_escape(description)}"
                  adtcore:masterLanguage="{self.language}">
  <adtcore:packageRef adtcore:uri="/sap/bc/adt/packages/{adt_name(package_name)}"
                      adtcore:type="DEVC/K"
                      adtcore:name="{package_name.upper()}"/>
  <blue:source>structure {name.upper()} {{
{self._xml_escape(fields_source)}
}}</blue:source>
</blue:blueSource>'''

        params = {}
        if transport:
            params['corrNr'] = transport

        # Use retry logic
        def do_request():
            # Rebuild headers inside the closure so CSRF-refresh retries pick up
            # the fresh token.
            headers = self._get_headers(
                'application/vnd.sap.adt.structures.v2+xml',
                'application/vnd.sap.adt.structures.v2+xml'
            )
            return self.session.post(
                f"{self.url}/sap/bc/adt/ddic/structures",
                headers=headers,
                data=structure_xml.encode('utf-8'),
                params=params,
                timeout=self.timeout_default
            )

        response = self._retry_request(do_request, f'Create structure {name}')

        if response.status_code in [200, 201]:
            object_url = response.headers.get('Location', f'/sap/bc/adt/ddic/structures/{adt_name(name)}')
            return {
                'success': True,
                'object_url': object_url,
                'message': f'Structure {name} created successfully'
            }
        if response.status_code == 405 and 'AlreadyExists' in response.text:
            object_url = f'/sap/bc/adt/ddic/structures/{adt_name(name)}'
            return {
                'success': True,
                'object_url': object_url,
                'message': f'Structure {name} already exists'
            }
        else:
            raise SAPADTError(
                f"Failed to create structure {name}",
                status_code=response.status_code,
                response_text=response.text,
                endpoint='/sap/bc/adt/ddic/structures'
            )

    def create_table(self, name, description, package_name, fields=None,
                     ref_structure=None, transport=None, table_category='TRANSP',
                     delivery_class='A', data_maintenance='RESTRICTED',
                     include_mandt=True):
        """Create a database table using blue source format with annotations

        Technical Settings (defaults - applied automatically by SAP):
            - Datenart (Data Class): APPL0
            - Größenkategorie (Size Category): 0
            - Pufferung (Buffering): nicht erlaubt (not allowed)
            - Protokollierung (Logging): ausgeschaltet (off)

        Args:
            name: Table name (e.g., 'ZAI_T_CUSTOMER')
            description: Table description text
            package_name: Package name
            fields: List of field definitions (mutually exclusive with ref_structure)
                Each field is a dict with:
                - 'name': Field name
                - 'type': ABAP type (e.g., 'char10', 'numc8', or data element name)
                - 'key': True if this is a key field (default: False)
                - 'null': True if null allowed (default: False)
                - 'description': Field description (optional, for comments)
                Note: MANDT is auto-added as first key field unless include_mandt=False
            ref_structure: Name of existing structure to reference (optional)
                If provided, fields parameter is ignored
            transport: Transport request number
            table_category: Table type - 'TRANSP' (transparent), 'POOL', 'CLUSTER' (default: 'TRANSP')
            delivery_class: Delivery class (default: 'A')
                - 'A': Application table (master/transaction data)
                - 'C': Customizing table
                - 'L': Temporary data, delivered empty
                - 'G': Customizing table, protected against SAP update
                - 'E': Control table, SAP and customer have separate key areas
                - 'S': System table, maintained only by SAP
                - 'W': System table, contents transportable via own TR objects
            data_maintenance: Data Browser/Table View Editing (default: 'RESTRICTED')
                - 'ALLOWED': Display/Maintenance Allowed (space in SE11)
                - 'RESTRICTED': Display/Maintenance Allowed with Restrictions
                - 'NOT_ALLOWED': Display/Maintenance Not Allowed
                - 'LIMITED': Only Display, No Maintenance
            include_mandt: Auto-add MANDT as first key field (default: True)
                Set to False only for client-independent tables

        Returns:
            dict with success status and object URL

        Examples:
            # Table with direct field definitions (MANDT auto-added)
            create_table('ZAI_T_CUSTOMER', 'Customer table', 'ZAI',
                        fields=[
                            {'name': 'ID', 'type': 'char10', 'key': True},
                            {'name': 'NAME', 'type': 'char50'}
                        ],
                        transport='TRXXXXXX')

            # Table referencing existing structure (recommended)
            create_table('ZAI_T_DATA', 'Data table', 'ZAI',
                        ref_structure='ZAI_S_CUSTOMER',
                        transport='TRXXXXXX')
        """
        # Validate inputs
        self._validate_object_name(name, 'Table')
        self._validate_package_name(package_name)
        self._validate_transport(transport)

        # Validate table parameters
        if fields and ref_structure:
            raise SAPValidationError(
                "Cannot specify both 'fields' and 'ref_structure'",
                field='fields'
            )

        if not fields and not ref_structure:
            raise SAPValidationError(
                "Must specify either 'fields' or 'ref_structure'",
                field='fields'
            )

        # Validate table category
        valid_categories = ['TRANSP', 'POOL', 'CLUSTER', 'VIEW']
        if table_category.upper() not in valid_categories:
            raise SAPValidationError(
                f"Invalid table_category '{table_category}'. Valid: {', '.join(valid_categories)}",
                field='table_category',
                value=table_category
            )

        # Validate delivery class
        valid_delivery = ['A', 'B', 'C', 'D', 'E', 'F', 'G', 'H', 'K', 'L', 'P', 'R', 'S', 'W']
        if delivery_class.upper() not in valid_delivery:
            raise SAPValidationError(
                f"Invalid delivery_class '{delivery_class}'. Valid: {', '.join(valid_delivery)}",
                field='delivery_class',
                value=delivery_class
            )

        # Validate data maintenance
        valid_maintenance = ['ALLOWED', 'RESTRICTED', 'NOT_ALLOWED', 'LIMITED']
        if data_maintenance.upper() not in valid_maintenance:
            raise SAPValidationError(
                f"Invalid data_maintenance '{data_maintenance}'. Valid: {', '.join(valid_maintenance)}",
                field='data_maintenance',
                value=data_maintenance
            )

        # Map table category to annotation format
        category_map = {
            'TRANSP': 'TRANSPARENT',
            'TRANSPARENT': 'TRANSPARENT',
            'POOL': 'POOL',
            'CLUSTER': 'CLUSTER',
            'VIEW': 'VIEW'
        }
        table_category_annotation = category_map.get(table_category.upper(), 'TRANSPARENT')

        # Ensure we have CSRF token
        if not self.csrf_token:
            self.fetch_csrf_token()

        if ref_structure:
            # Validate structure name format
            self._validate_object_name(ref_structure, 'Referenced Structure')
            # Reference mode: use include structure syntax
            fields_source = f'  include {ref_structure.upper()};'
        else:
            # Direct field definitions
            # Auto-add MANDT as first key field if include_mandt=True
            if include_mandt:
                has_mandt = any(f.get('name', '').upper() == 'MANDT' for f in fields)
                if not has_mandt:
                    fields = [{'name': 'MANDT', 'type': 'mandt', 'key': True}] + list(fields)

            field_lines = []
            for field in fields:
                field_name = field.get('name', '')
                field_type = field.get('type', 'char10')
                is_key = field.get('key', False)
                is_null = field.get('null', False)
                field_desc = field.get('description', '')

                # Add comment if description provided
                if field_desc:
                    field_lines.append(f'  "// {field_desc}')

                # Build field definition
                key_part = 'key ' if is_key else ''
                null_part = 'not null' if not is_null else ''
                null_part = f' {null_part}' if null_part else ''

                field_lines.append(f'  {key_part}{field_name}: {field_type}{null_part};')

            fields_source = '\n'.join(field_lines)

        # Build DDL source with annotations
        ddl_source = f'''@EndUserText.label : '{description}'
@AbapCatalog.tableCategory : #{table_category_annotation}
@AbapCatalog.deliveryClass : #{delivery_class.upper()}
@AbapCatalog.dataMaintenance : #{data_maintenance.upper()}
define table {name.lower()} {{
{fields_source}
}}'''

        # Build XML with blueSource format
        # IMPORTANT: adtcore:type="TABL/DT" is required to create a database table
        # Without it, SAP creates a structure (TABL/DS) instead
        table_xml = f'''<?xml version="1.0" encoding="UTF-8"?>
<blue:blueSource xmlns:blue="http://www.sap.com/wbobj/blue"
                  xmlns:adtcore="http://www.sap.com/adt/core"
                  adtcore:name="{name.upper()}"
                  adtcore:type="TABL/DT"
                  adtcore:description="{self._xml_escape(description)}"
                  adtcore:masterLanguage="{self.language}">
  <adtcore:packageRef adtcore:uri="/sap/bc/adt/packages/{adt_name(package_name)}"
                      adtcore:type="DEVC/K"
                      adtcore:name="{package_name.upper()}"/>
  <blue:source>{self._xml_escape(ddl_source)}</blue:source>
</blue:blueSource>'''

        params = {}
        if transport:
            params['corrNr'] = transport

        def make_request():
            # Rebuild headers inside the closure so CSRF-refresh retries pick up
            # the fresh token — same reason as create_cds_view above.
            headers = self._get_headers(
                'application/vnd.sap.adt.tables.v2+xml',
                'application/vnd.sap.adt.tables.v2+xml'
            )
            return self.session.post(
                f"{self.url}/sap/bc/adt/ddic/tables",
                headers=headers,
                data=table_xml.encode('utf-8'),
                params=params,
                timeout=self.timeout_default
            )

        response = self._retry_request(make_request, operation=f'create table {name}')

        if response.status_code in [200, 201]:
            object_url = response.headers.get('Location', f'/sap/bc/adt/ddic/tables/{adt_name(name)}')
            return {
                'success': True,
                'object_url': object_url,
                'message': f'Table {name} created successfully'
            }
        else:
            raise SAPADTError(
                f"Failed to create table {name}",
                status_code=response.status_code,
                response_text=response.text,
                endpoint='/sap/bc/adt/ddic/tables'
            )

    def _validate_cds_source(self, cds_source):
        """Validate CDS source code

        Args:
            cds_source: CDS DDL source code

        Raises:
            SAPValidationError: If CDS source is invalid
        """
        if not cds_source or not isinstance(cds_source, str):
            raise SAPValidationError(
                "CDS source code must be a non-empty string",
                field='cds_source'
            )

        # A DDL source is not always "DEFINE VIEW ... SELECT FROM". The literal
        # substring check rejected every modern form whose words are not adjacent
        # -- `define root view entity` most importantly, which is what every RAP
        # root is -- while `define view entity` passed only by accident, its
        # uppercase happening to contain "DEFINE VIEW". And SELECT FROM is absent
        # by design from projections (`as projection on`), abstract and custom
        # entities, and hierarchies.
        cds_upper = cds_source.upper()
        statement = re.search(
            r'\bDEFINE\s+(?:ROOT\s+|TRANSIENT\s+|ABSTRACT\s+|CUSTOM\s+)*'
            r'(?:VIEW|ENTITY|HIERARCHY|TABLE\s+FUNCTION)\b', cds_upper)
        if not statement:
            raise SAPValidationError(
                "CDS source must contain a DEFINE ... VIEW/ENTITY/HIERARCHY/TABLE FUNCTION "
                "statement (e.g. 'define view entity', 'define root view entity', "
                "'define abstract entity', 'define table function')",
                field='cds_source'
            )
        # A data source is required only for the forms that read one. Abstract and
        # custom entities declare a shape and select from nothing; a table function
        # returns what its AMDP method computes (`implemented by method`). The
        # table function was refused here until 2026-12-15 (DAD -> NR4 transfer).
        declares_only = re.search(
            r'\bDEFINE\s+(?:(?:ABSTRACT|CUSTOM)\s+ENTITY|TABLE\s+FUNCTION)\b', cds_upper)
        if not declares_only and not re.search(
                r'\bSELECT\s+FROM\b|\bPROJECTION\s+ON\b|\bHIERARCHY\s*\(', cds_upper):
            raise SAPValidationError(
                "CDS source names no data source: expected SELECT FROM, "
                "PROJECTION ON, or a HIERARCHY(...) clause",
                field='cds_source'
            )

    def create_cds_view(self, name, cds_source, description, package_name, transport=None):
        """Create a CDS (Core Data Services) view using DDL source

        Args:
            name: CDS view name (e.g., 'ZAI_C_CUSTOMER')
            cds_source: CDS DDL source code (SQL-like syntax with annotations)
            description: View description text
            package_name: Package name
            transport: Transport request number

        Returns:
            dict with success status and object URL

        Examples:
            Simple CDS view:
            ```python
            cds_source = '''@AbapCatalog.sqlViewName: 'ZAI_C_CUSTOMER'
            @AccessControl.authorizationCheck: #CHECK

            define view ZAI_C_CUSTOMER as
            select from zai_t_customer
            {
              key customer_id,
              customer_name,
              status
            }'''
            ```

            CDS view with WHERE clause:
            ```python
            cds_source = '''@AbapCatalog.sqlViewName: 'ZAI_C_ACTIVE'
            @EndUserText.label: 'Active Customers'

            define view ZAI_C_ACTIVE as
            select from zai_t_customer
            {
              key customer_id,
              customer_name
            }
            where status = 'A'
            '''
            ```
        """
        # Validate inputs
        self._validate_object_name(name, 'CDS View')
        self._validate_package_name(package_name)
        self._validate_transport(transport)
        self._validate_cds_source(cds_source)

        # Ensure we have CSRF token
        if not self.csrf_token:
            self.fetch_csrf_token()

        # Build XML with DDL source format
        cds_xml = f'''<?xml version="1.0" encoding="UTF-8"?>
<ddl:ddlSource xmlns:ddl="http://www.sap.com/adt/ddic/ddlsources"
                 xmlns:adtcore="http://www.sap.com/adt/core"
                 adtcore:name="{name.upper()}"
                 adtcore:description="{self._xml_escape(description)}"
                 adtcore:masterLanguage="{self.language}">
  <adtcore:packageRef adtcore:uri="/sap/bc/adt/packages/{adt_name(package_name)}"
                      adtcore:type="DEVC/K"
                      adtcore:name="{package_name.upper()}"/>
  <ddl:sourceMainArtifact>
    <ddl:artifactType>ddlSource</ddl:artifactType>
    <ddl:source>{self._xml_escape(cds_source)}</ddl:source>
  </ddl:sourceMainArtifact>
</ddl:ddlSource>'''

        params = {}
        if transport:
            params['corrNr'] = transport

        def make_request():
            # Rebuild headers inside the closure so CSRF-refresh retries pick up
            # the fresh token (see fetch_csrf_token force_refresh path).
            # Built once outside, this closure re-sent the STALE token on every
            # retry: _retry_request refreshes self.csrf_token but cannot reach a
            # headers dict it never sees, so the call burned all three attempts
            # on "CSRF token validation failed" and reported "Unknown error".
            headers = self._get_headers(
                'application/vnd.sap.adt.ddlSource+xml',
                'application/vnd.sap.adt.ddlSource+xml'
            )
            return self.session.post(
                f"{self.url}/sap/bc/adt/ddic/ddl/sources",
                headers=headers,
                data=cds_xml.encode('utf-8'),
                params=params,
                timeout=self.timeout_default
            )

        response = self._retry_request(make_request, operation=f'create CDS view {name}')

        if response.status_code in [200, 201]:
            object_url = response.headers.get('Location', f'/sap/bc/adt/ddic/ddl/sources/{adt_name(name)}')
            return {
                'success': True,
                'object_url': object_url,
                'message': f'CDS view {name} created successfully'
            }
        if response.status_code == 405 and 'AlreadyExists' in response.text:
            object_url = f'/sap/bc/adt/ddic/ddl/sources/{adt_name(name)}'
            return {
                'success': True,
                'object_url': object_url,
                'message': f'CDS view {name} already exists'
            }
        else:
            raise SAPADTError(
                f"Failed to create CDS view {name}",
                status_code=response.status_code,
                response_text=response.text,
                endpoint='/sap/bc/adt/ddic/ddl/sources'
            )

    # Source-bearing object types: the definition IS its text, so they are created
    # as an EMPTY shell and populated by a normal source push. Every entry was read
    # off a live system before being written down (NR4/NS4, 2026-08-11) -- the
    # media types in particular are not guessable, and a wrong Accept answers 406
    # in a way that reads exactly like "object missing".
    #
    # Tables, structures and behaviour definitions share one root element
    # (blue:blueSource) and differ only in path, adtcore type and media type.
    # Service definitions have their own root, hence the per-kind `root`/`ns`.
    _BLUE_NS = ('xmlns:blue="http://www.sap.com/wbobj/blue" '
                'xmlns:abapsource="http://www.sap.com/adt/abapsource" '
                'xmlns:adtcore="http://www.sap.com/adt/core"')
    _SRVD_NS = ('xmlns:srvd="http://www.sap.com/adt/ddic/srvdsources" '
                'xmlns:abapsource="http://www.sap.com/adt/abapsource" '
                'xmlns:adtcore="http://www.sap.com/adt/core"')
    _DDL_NS = ('xmlns:ddl="http://www.sap.com/adt/ddic/ddlsources" '
               'xmlns:abapsource="http://www.sap.com/adt/abapsource" '
               'xmlns:adtcore="http://www.sap.com/adt/core"')

    SOURCE_SHELL_KINDS = {
        'table': {
            'path': 'ddic/tables', 'adt_type': 'TABL/DT',
            'ct': 'application/vnd.sap.adt.tables.v2+xml',
            'root': 'blue:blueSource', 'ns': _BLUE_NS, 'extra': ''},
        'structure': {
            'path': 'ddic/structures', 'adt_type': 'TABL/DS',
            'ct': 'application/vnd.sap.adt.structures.v2+xml',
            'root': 'blue:blueSource', 'ns': _BLUE_NS, 'extra': ''},
        'behaviordefinition': {
            'path': 'bo/behaviordefinitions', 'adt_type': 'BDEF/BDO',
            'ct': 'application/vnd.sap.adt.blues.v1+xml',
            'root': 'blue:blueSource', 'ns': _BLUE_NS, 'extra': ''},
        'servicedefinition': {
            'path': 'ddic/srvd/sources', 'adt_type': 'SRVD/SRV',
            'ct': 'application/vnd.sap.adt.ddic.srvd.v1+xml',
            'root': 'srvd:srvdSource', 'ns': _SRVD_NS,
            # srvdSourceType="S" is what makes it a Service Definition rather than
            # another srvd flavour; it is on every live object read.
            'extra': 'srvd:srvdSourceType="S"'},
        'cds': {
            'path': 'ddic/ddl/sources', 'adt_type': 'DDLS/DF',
            'ct': 'application/vnd.sap.adt.ddlSource+xml',
            'root': 'ddl:ddlSource', 'ns': _DDL_NS, 'extra': '',
            # ddlSource reports a BARE sourceUri; blueSource reports "./<name>/...".
            # Read off a live object rather than assumed -- the shapes really do
            # differ between these endpoints.
            'src_uri': 'source/main'},
    }

    def create_source_object_shell(self, name, kind, description, package_name,
                                   transport=None):
        """Create an EMPTY source-bearing DDIC object, ready for a source push.

        This is the create half of the source-based path: POST the shell, then
        write the real DDL with the normal push. It exists alongside
        create_table()/create_structure() rather than replacing them, because the
        two answer different questions:

          create_table(fields=[...])  build a NEW table from a specification
          this                        reproduce an EXISTING table from its own DDL

        The distinction is not stylistic. Reducing a real customer table to a
        field list drops keys, foreign keys, technical settings and .INCLUDEs --
        everything that makes it that table rather than a table with the same
        columns. Cross-system transfer needs the second question answered, and
        before this the engine could only answer the first (measured: adt_create
        on a table returned "Unsupported object type: TABL/DT").

        Args:
            name: object name
            kind: 'table' or 'structure'
            description: short text (SAP requires one at create)
            package_name: target package
            transport: transport request; required for any transported package

        Returns:
            dict(success, object_url, message). An existing object is SUCCESS --
            create is idempotent here, because the source push that follows is
            what actually carries the content.
        """
        if kind not in self.SOURCE_SHELL_KINDS:
            raise SAPADTError("create_source_object_shell: unsupported kind '%s' "
                              "(expected one of %s)"
                              % (kind, ', '.join(sorted(self.SOURCE_SHELL_KINDS))))
        spec = self.SOURCE_SHELL_KINDS[kind]
        url_path, adt_type, content_type = spec['path'], spec['adt_type'], spec['ct']

        self._validate_object_name(name, kind)
        self._validate_package_name(package_name)
        self._validate_transport(transport)

        if not self.csrf_token:
            self.fetch_csrf_token()

        def esc(v):
            return (str(v).replace('&', '&amp;').replace('<', '&lt;')
                    .replace('>', '&gt;').replace('"', '&quot;'))

        root, extra = spec['root'], (' ' + spec['extra'] if spec['extra'] else '')
        src_uri = spec.get('src_uri') or f'./{name.lower()}/source/main'
        shell_xml = f'''<?xml version="1.0" encoding="UTF-8"?>
<{root} {spec['ns']}{extra}
    abapsource:sourceUri="{src_uri}"
    adtcore:name="{esc(name.upper())}"
    adtcore:type="{adt_type}"
    adtcore:description="{esc(description)}"
    adtcore:masterLanguage="{self.language}">
  <adtcore:packageRef adtcore:uri="/sap/bc/adt/packages/{adt_name(package_name)}"
                      adtcore:type="DEVC/K"
                      adtcore:name="{esc(package_name.upper())}"/>
</{root}>'''

        params = {'corrNr': transport} if transport else {}
        object_url = f'/sap/bc/adt/{url_path}/{adt_name(name)}'

        def exists():
            """Is the object there? Accept MUST be the endpoint's own media type.

            With the default Accept this GET answers 406
            ExceptionResourceNotAcceptable, which reads exactly like "missing" --
            and an existence check that mistakes 406 for absence is worse than no
            check at all.
            """
            try:
                r = self.session.get(f"{self.url}{object_url}",
                                     headers=self._get_headers(content_type,
                                                               content_type),
                                     timeout=self.timeout_short)
                return r.status_code == 200
            except Exception:
                return False

        # ASK BEFORE CREATING. Not an optimisation -- the only reliable order.
        # _retry_request treats a 4xx as retryable and, after three attempts,
        # raises SAPConnectionError("Unknown error"): the create response never
        # comes back, so no amount of status inspection afterwards can recognise
        # "already exists". Measured on NS4 2026-08-11, where a second create cost
        # three round trips and then reported a connection problem for an object
        # sitting right there. Probing first also makes a re-run after a partial
        # transfer cheap instead of three-times-slow on everything that landed.
        if exists():
            return {'success': True, 'object_url': object_url,
                    'message': f'{kind} {name.upper()} already exists'}

        # The existence probe above is a GET on the same stateful session, and it
        # can leave the CSRF token stale. Refresh AFTER probing, not before.
        self.fetch_csrf_token(force_refresh=True)

        def make_request():
            # Headers are built per attempt, deliberately. _retry_request fetches
            # a fresh CSRF token and retries on 403 "CSRF token validation
            # failed" -- but a header dict captured once, outside the closure,
            # keeps sending the stale token and every retry fails the same way.
            # The retry then reports "Unknown error after 3 retries", which says
            # nothing about the actual 403.
            return self.session.post(
                f"{self.url}/sap/bc/adt/{url_path}",
                headers=self._get_headers(content_type, content_type),
                data=shell_xml.encode('utf-8'),
                params=params,
                timeout=self.timeout_default
            )

        try:
            response = self._retry_request(
                make_request, operation=f'create {kind} shell {name}')
        except Exception as exc:
            # The create may still have landed before whatever went wrong. SAP is
            # the source of truth, not the response we did or did not get.
            if exists():
                return {'success': True, 'object_url': object_url,
                        'message': f'{kind} {name.upper()} created '
                                   f'(verified by existence after: {exc})'}
            raise

        if response.status_code in (200, 201) or exists():
            return {'success': True, 'object_url': object_url,
                    'message': f'{kind} shell {name.upper()} created'}

        raise SAPADTError(
            f"Failed to create {kind} shell {name}",
            status_code=response.status_code,
            response_text=response.text,
            endpoint=f'/sap/bc/adt/{url_path}')

    SRVB_PATH = 'businessservices/bindings'
    SRVB_CT = 'application/vnd.sap.adt.businessservices.servicebinding.v2+xml'

    def create_service_binding(self, name, description, package_name,
                               service_definition, binding_version='V4',
                               binding_category='0', contract=None,
                               binding_type='ODATA', transport=None):
        """Create a service binding (SRVB) bound to an existing service definition.

        A binding is not source-bearing: the object IS this XML. The caller passes
        the version/category/(contract) triple READ FROM THE SOURCE OBJECT rather
        than a binding-kind label, and that is deliberate -- measured on NR4/NS4
        2026-08-11:

          - the NAME does not tell you the kind. ZFI011_SB_ORD_DLV_DTL_O4 is a V2
            binding; ZOO005_ODS_MATERIAL_V2 is a V4 one.
          - `contract` is a property of the SYSTEM, not of the kind: every readable
            binding on NS4 carries contract="C1" including a V2 one, while the
            equivalent object on NR4 carries none at all.

        A label -> triple mapping therefore has to guess where the source already
        holds the answer, so this API takes the answer.

        `service_definition` must be the name ON THE TARGET. A binding that keeps
        the source SRVD name activates cleanly and serves the wrong definition.

        Note that creating a binding is not delivering it -- see
        publish_service_binding().
        """
        self._validate_object_name(name, 'service binding')
        self._validate_package_name(package_name)
        self._validate_transport(transport)
        if not service_definition:
            raise SAPADTError("create_service_binding: service_definition is "
                              "required; a binding with no definition is not a "
                              "thing SAP can create")

        object_url = f'/sap/bc/adt/{self.SRVB_PATH}/{adt_name(name)}'

        def exists():
            try:
                r = self.session.get(f"{self.url}{object_url}",
                                     headers=self._get_headers(self.SRVB_CT,
                                                               self.SRVB_CT),
                                     timeout=self.timeout_short)
                return r.status_code == 200
            except Exception:
                return False

        if exists():
            return {'success': True, 'object_url': object_url,
                    'message': f'service binding {name.upper()} already exists'}

        def esc(v):
            return (str(v).replace('&', '&amp;').replace('<', '&lt;')
                    .replace('>', '&gt;').replace('"', '&quot;'))

        contract_attr = f' srvb:contract="{esc(contract)}"' if contract else ''
        # implementation is left empty on purpose: SAP fills it with the binding's
        # own name at create time (measured on four live bindings, all of which
        # carry their own name there).
        binding_xml = f'''<?xml version="1.0" encoding="UTF-8"?>
<srvb:serviceBinding xmlns:srvb="http://www.sap.com/adt/ddic/ServiceBindings"
                     xmlns:adtcore="http://www.sap.com/adt/core"{contract_attr}
    adtcore:name="{esc(name.upper())}"
    adtcore:type="SRVB/SVB"
    adtcore:description="{esc(description)}"
    adtcore:masterLanguage="{self.language}">
  <adtcore:packageRef adtcore:uri="/sap/bc/adt/packages/{adt_name(package_name)}"
                      adtcore:type="DEVC/K"
                      adtcore:name="{esc(package_name.upper())}"/>
  <srvb:services srvb:name="{esc(name.upper())}">
    <srvb:content srvb:version="0001">
      <srvb:serviceDefinition adtcore:type="SRVD/SRV"
                              adtcore:name="{esc(service_definition.upper())}"/>
    </srvb:content>
  </srvb:services>
  <srvb:binding srvb:type="{esc(binding_type)}" srvb:version="{esc(binding_version)}"
                srvb:category="{esc(binding_category)}">
    <srvb:implementation adtcore:name=""/>
  </srvb:binding>
</srvb:serviceBinding>'''

        self.fetch_csrf_token(force_refresh=True)
        params = {'corrNr': transport} if transport else {}

        def make_request():
            # Headers per attempt: a dict captured outside the closure keeps
            # sending a stale CSRF token through every retry.
            return self.session.post(
                f"{self.url}/sap/bc/adt/{self.SRVB_PATH}",
                headers=self._get_headers(self.SRVB_CT, self.SRVB_CT),
                data=binding_xml.encode('utf-8'),
                params=params,
                timeout=self.timeout_default)

        try:
            response = self._retry_request(
                make_request, operation=f'create service binding {name}')
        except Exception as exc:
            if exists():
                return {'success': True, 'object_url': object_url,
                        'message': f'service binding {name.upper()} created '
                                   f'(verified by existence after: {exc})'}
            raise

        if response.status_code in (200, 201) or exists():
            return {'success': True, 'object_url': object_url,
                    'message': f'service binding {name.upper()} created'}
        raise SAPADTError(f"Failed to create service binding {name}",
                          status_code=response.status_code,
                          response_text=response.text,
                          endpoint=f'/sap/bc/adt/{self.SRVB_PATH}')

    def unpublish_service_binding(self, name, odata_version='V4',
                                  service_version='0001'):
        """Withdraw a binding's local service endpoint. The inverse of publish.

        Added 2026-08-20 because the engine could create a published service it
        could not remove: SAP refuses to delete a published binding (`412 Service
        endpoint of Service Binding X is published`), and refuses to delete the
        service definition while the binding exists (`404 Prerequisites ... are not
        fulfilled`). A whole RAP stack was therefore undeletable, and clearing it
        needed another client (run 3 / COMPARISON3, gap 2).

        Same shape as publish -- ADT's own inverse job -- so if publish works here,
        this does too. `published` in the result is what the caller should check;
        `adt_service_binding_status` reads `srvb:published` off the object for an
        independent answer.
        """
        base = 'odatav2' if str(odata_version).upper().endswith('2') else 'odatav4'
        svc = name.upper()
        url = (f"{self.url}/sap/bc/adt/businessservices/{base}/unpublishjobs"
               f"?servicename={svc}&serviceversion={service_version}")
        body = ('<adtcore:objectReferences '
                'xmlns:adtcore="http://www.sap.com/adt/core">'
                f'<adtcore:objectReference adtcore:name="{svc}"/>'
                '</adtcore:objectReferences>')

        self.fetch_csrf_token(force_refresh=True)
        headers = self._get_headers('application/*', 'application/xml')
        response = self.session.post(url, headers=headers,
                                     data=body.encode('utf-8'),
                                     timeout=self.timeout_long)
        text = response.text or ''

        def pick(tag):
            m = re.search(rf'<{tag}>([^<]*)</{tag}>', text, re.I)
            return m.group(1) if m else ''

        severity = pick('SEVERITY') or ('OK' if response.status_code == 200 else 'ERROR')
        ok = severity.upper() != 'ERROR'
        return {'severity': severity,
                'short_text': pick('SHORT_TEXT'),
                'long_text': pick('LONG_TEXT'),
                # `published` is the state AFTERWARDS, so it reads the same way as
                # publish's: True means there is a live endpoint. Unpublishing
                # successfully therefore reports published=False.
                'published': not ok,
                'unpublished': ok,
                'status_code': response.status_code}

    def publish_service_binding(self, name, odata_version='V4',
                                service_version='0001'):
        """Publish a binding's local service endpoint. Activation is NOT delivery.

        An activated but unpublished binding sits in the object list looking
        healthy while the OData service does not exist -- found live on NS4, where
        a test-harness binding had been sitting unpublished. `srvb:published` on
        the binding XML is the readable proof, so the caller can verify rather
        than trust this call's answer.

        Returns dict(severity, short_text, long_text, published). A non-ERROR
        severity means published. "Service Definition ... not yet active" is the
        known transient: publish belongs at the END of a run, after the whole RAP
        stack has activated.
        """
        base = 'odatav2' if str(odata_version).upper().endswith('2') else 'odatav4'
        svc = name.upper()
        url = (f"{self.url}/sap/bc/adt/businessservices/{base}/publishjobs"
               f"?servicename={svc}&serviceversion={service_version}")
        body = ('<adtcore:objectReferences '
                'xmlns:adtcore="http://www.sap.com/adt/core">'
                f'<adtcore:objectReference adtcore:name="{svc}"/>'
                '</adtcore:objectReferences>')

        self.fetch_csrf_token(force_refresh=True)
        headers = self._get_headers('application/*', 'application/xml')
        response = self.session.post(url, headers=headers,
                                     data=body.encode('utf-8'),
                                     timeout=self.timeout_long)
        text = response.text or ''

        def pick(tag):
            m = re.search(rf'<{tag}>([^<]*)</{tag}>', text, re.I)
            return m.group(1) if m else ''

        severity = pick('SEVERITY') or ('OK' if response.status_code == 200 else 'ERROR')
        return {'severity': severity,
                'short_text': pick('SHORT_TEXT'),
                'long_text': pick('LONG_TEXT'),
                'published': severity.upper() != 'ERROR',
                'status_code': response.status_code}

    def get_ddic_object(self, object_type, name):
        """Get DDIC object XML

        Args:
            object_type: Type ('dataelement', 'domain', 'table', 'structure', 'tabletype')
            name: Object name

        Returns:
            XML string
        """
        type_map = {
            'dataelement': ('application/vnd.sap.adt.dataelements.v2+xml', 'dataelements'),
            'domain': ('application/vnd.sap.adt.domains.v2+xml', 'domains'),
            'table': ('application/vnd.sap.adt.tables.v2+xml', 'tables'),
            'structure': ('application/vnd.sap.adt.structures.v2+xml', 'structures'),
            'tabletype': ('application/vnd.sap.adt.tabletype.v1+xml', 'tabletypes')
        }

        if object_type not in type_map:
            raise ValueError(f"Unsupported DDIC object type: {object_type}")

        accept_type, endpoint = type_map[object_type]
        headers = self._get_headers(accept_type)

        response = self.session.get(
            f"{self.url}/sap/bc/adt/ddic/{endpoint}/{adt_name(name)}",
            headers=headers,
            timeout=self.timeout_short
        )

        if response.status_code == 200:
            return response.text
        else:
            raise SAPADTError(
                f"Failed to get {object_type}",
                status_code=response.status_code,
                response_text=response.text[:4000]
            )

    def create_type_group(self, name, types_and_constants, description, package_name, transport=None,
                          local=False):
        """Create a Type Group (TYPE)

        Type groups are legacy ABAP constructs for defining reusable types and constants.
        They use the TYPE-POOLS statement.

        Args:
            name: Type group name (e.g., 'ZAI_TYPES')
            types_and_constants: ABAP source code containing TYPES and CONSTANTS definitions
                               (should NOT include 'type-pool' statement - that's added automatically)
            description: Short description
            package_name: Development class/package
            transport: Transport request (optional)
            local: True when the package takes no request (SAP records no changes in it)

        Returns:
            dict with success status and object URL

        Example:
            types_consts = '''
types:
  zai_status_type type c length 1.

constants:
  zai_status_active type zai_status_type value 'A',
  zai_status_inactive type zai_status_type value 'I'.
'''
            create_type_group('ZAI_TYPES', types_consts, 'ZAI Type Definitions', 'ZAI', 'FIDK901433')
        """
        if not transport and not local:
            raise ValueError("Transport request is required for type group creation")

        # Build the ABAP source code
        # Type groups must start with 'type-pool name.'
        source_code = f"type-pool {name.lower()} .\n\n"
        source_code += f"************************************************************************\n"
        source_code += f"* {description}\n"
        source_code += f"************************************************************************\n\n"
        source_code += types_and_constants.strip()

        # Type groups use atypgr:abapTypeGroup namespace format
        # The source code is uploaded separately
        typegroup_xml = f'''<?xml version="1.0" encoding="UTF-8"?>
<atypgr:abapTypeGroup xmlns:atypgr="http://www.sap.com/adt/ddic/typegroups"
                       xmlns:adtcore="http://www.sap.com/adt/core"
                       adtcore:name="{name.upper()}"
                       adtcore:description="{self._xml_escape(description)}"
                       adtcore:masterLanguage="{self.language}">
  <adtcore:packageRef adtcore:uri="/sap/bc/adt/packages/{adt_name(package_name)}"
                      adtcore:type="DEVC/K"
                      adtcore:name="{package_name.upper()}"/>
</atypgr:abapTypeGroup>'''

        self.fetch_csrf_token()

        headers = self._get_headers(
            accept_type="application/vnd.sap.adt.ddic.typegroups.v2+xml",
            content_type="application/vnd.sap.adt.ddic.typegroups.v2+xml"
        )

        params = {}
        if transport:
            params['corrNr'] = transport

        # Create type group metadata first
        # Through _request_with_csrf_retry: a bare POST dies on a stale cached
        # token with a flat 403 and no recovery. The helper refreshes the token
        # AND writes it back into these headers.
        response = self._request_with_csrf_retry(
            'post',
            f"{self.url}/sap/bc/adt/ddic/typegroups",
            headers=headers,
            data=typegroup_xml.encode('utf-8'),
            params=params,
            timeout=self.timeout_default
        )

        if response.status_code not in [200, 201]:
            if response.status_code == 403 and 'already exists' in response.text.lower():
                object_url = f'/sap/bc/adt/ddic/typegroups/{adt_name(name)}'
                return {
                    'success': True,
                    'existed': True,
                    'object_url': object_url,
                    'message': f'Type group {name} already exists; the source given here was '
                               f'NOT sent. Write it with adt_push (object_type "typegroup").'
                }
            raise SAPADTError(
                f"Failed to create type group {name}",
                status_code=response.status_code,
                response_text=response.text,
                endpoint='/sap/bc/adt/ddic/typegroups'
            )

        # Now upload the source code
        # The URL is constructed from the type group name (lowercase)
        object_url = f'/sap/bc/adt/ddic/typegroups/{adt_name(name)}'
        source_url = f"{self.url}{object_url}/source/main"

        # Through set_object_source, not a bare PUT: writing an object's source
        # needs a lock handle and the CTS registration that goes with it. The bare
        # PUT answered 400 with nothing to act on.
        self.set_object_source(f"{object_url}/source/main", source_code,
                               lock_handle=None, transport=transport)

        return {
            'success': True,
            'object_url': object_url,
            'message': f'Type group {name} created successfully'
        }

    def create_function_group(self, name, description, package_name, transport=None, local=False):
        """Create a Function Group (FUGR)

        Function groups are containers for function modules. A function group must
        exist before creating function modules within it.

        Args:
            name: Function group name (e.g., 'ZAI_FG_CUSTOMER')
            description: Short description
            package_name: Development class/package. Use '$TMP' for a local (non-
                transportable) object — then no transport is required.
            transport: Transport request (optional; not needed for $TMP/local)
            local: True when the package takes no request (SAP records no changes in it)

        Returns:
            dict with success status and object URL

        Example:
            create_function_group('ZAI_FG_CUSTOMER', 'Customer Function Modules', 'ZAI', 'TRXXXXXX')
            create_function_group('ZAI_FG_SCREEN_GEN', 'Screen generator', '$TMP')  # local
        """
        is_local = local or package_name.upper() == '$TMP'
        if not transport and not is_local:
            raise ValueError("Transport request is required for function group creation "
                             "(use package_name='$TMP' for a local object)")

        fugr_xml = f'''<?xml version="1.0" encoding="UTF-8"?>
<group:abapFunctionGroup xmlns:group="http://www.sap.com/adt/functions/groups"
                         xmlns:adtcore="http://www.sap.com/adt/core"
                         adtcore:name="{name.upper()}"
                         adtcore:description="{self._xml_escape(description)}"
                         adtcore:masterLanguage="{self.language}">
  <adtcore:packageRef adtcore:uri="/sap/bc/adt/packages/{adt_name(package_name)}"
                      adtcore:type="DEVC/K"
                      adtcore:name="{package_name.upper()}"/>
</group:abapFunctionGroup>'''

        headers = self._get_headers(
            accept_type="application/vnd.sap.adt.functions.groups.v2+xml",
            content_type="application/vnd.sap.adt.functions.groups.v2+xml"
        )

        params = {}
        if transport:
            params['corrNr'] = transport

        # CSRF-retry wrapper: a stale/expired CSRF token returns 403 and was the
        # observed root cause of FG creation failures (force-refresh + 1 retry).
        response = self._request_with_csrf_retry(
            'post',
            f"{self.url}/sap/bc/adt/functions/groups",
            headers=headers,
            data=fugr_xml.encode('utf-8'),
            params=params,
            timeout=self.timeout_default
        )

        if response.status_code in [200, 201]:
            object_url = f'/sap/bc/adt/functions/groups/{adt_name(name)}'
            return {
                'success': True,
                'object_url': object_url,
                'message': f'Function group {name} created successfully'
            }
        # Already-exists is 405 (AlreadyExists) on some releases and 400
        # ExceptionResourceAlreadyExists on others — treat both as idempotent success.
        if 'AlreadyExists' in response.text and response.status_code in (400, 405):
            object_url = f'/sap/bc/adt/functions/groups/{adt_name(name)}'
            return {
                'success': True,
                'object_url': object_url,
                'message': f'Function group {name} already exists'
            }
        raise SAPADTError(
            f"Failed to create function group {name}",
            status_code=response.status_code,
            response_text=response.text,
            endpoint='/sap/bc/adt/functions/groups'
        )

    def create_function_module(self, name, function_group, description, import_params=None,
                              export_params=None, changing_params=None, tables=None,
                              exceptions=None, transport=None, local=False):
        """Create a Function Module shell within a Function Group.

        This creates the FM shell only. The interface (IMPORTING/EXPORTING/CHANGING/
        TABLES/EXCEPTIONS) is NOT added here — it is set later by pushing the full
        source via set_function_module_source(), where the signature is written as
        INLINE ABAP clauses after the FUNCTION line (the SE37-style *" comment block
        is rejected by ADT). The processing type (RFC, update) is not a create
        attribute: set_function_module_processing() writes it afterwards.

        Args:
            name: Function module name (e.g., 'ZAI_GET_CUSTOMER')
            function_group: Parent function group name (must exist)
            description: Short description
            import_params/export_params/changing_params/tables/exceptions: reserved
                (the signature is written as inline clauses in the pushed source).
            transport: Transport request (optional; not needed for local/$TMP)
            local: True for a local ($TMP) object — no transport required.

        Returns:
            dict with success status and object URL

        Example:
            create_function_module('ZAI_GET_CUSTOMER', 'ZAI_FG_CUSTOMER', 'Get Customer', transport='TRX')
            create_function_module('ZND_FM_SCREEN_GEN', 'ZND_FG_AUTO_GEN', 'Gen', local=True)
        """
        if not transport and not local:
            raise ValueError("Transport request is required for function module creation "
                             "(pass local=True for a $TMP object)")

        # masterLanguage so the short text is stored under the login language. No
        # processingType here — it is rejected at create time; it is set afterwards by
        # set_function_module_processing().
        fm_xml = f'''<?xml version="1.0" encoding="UTF-8"?>
<fmodule:abapFunctionModule xmlns:fmodule="http://www.sap.com/adt/functions/fmodules"
                            xmlns:adtcore="http://www.sap.com/adt/core"
                            adtcore:name="{name.upper()}"
                            adtcore:description="{self._xml_escape(description)}"
                            adtcore:masterLanguage="{self.language}">
</fmodule:abapFunctionModule>'''

        self.fetch_csrf_token()

        headers = self._get_headers(
            accept_type="application/vnd.sap.adt.functions.fmodules.v2+xml",
            content_type="application/vnd.sap.adt.functions.fmodules+xml"
        )

        params = {}
        if transport:
            params['corrNr'] = transport

        # Create function module metadata (CSRF-retry: stale token -> 403 was the
        # observed FM-create root cause).
        response = self._request_with_csrf_retry(
            'post',
            f"{self.url}/sap/bc/adt/functions/groups/{adt_name(function_group)}/fmodules",
            headers=headers,
            data=fm_xml.encode('utf-8'),
            params=params,
            timeout=self.timeout_default
        )

        object_url = f'/sap/bc/adt/functions/groups/{adt_name(function_group)}/fmodules/{adt_name(name)}'

        # Already-exists: 405 (AlreadyExists) on some releases, 400
        # ExceptionResourceAlreadyExists on others — treat both as idempotent success.
        if response.status_code not in [200, 201]:
            if 'AlreadyExists' in response.text and response.status_code in (400, 405):
                return {
                    'success': True,
                    'object_url': object_url,
                    'message': f'Function module {name} already exists'
                }
            raise SAPADTError(
                f"Failed to create function module",
                status_code=response.status_code,
                response_text=response.text[:4000]
            )

        return {
            'success': True,
            'object_url': object_url,
            'message': f'Function module {name} created (shell; push full source incl. inline signature)'
        }

    def _locked_source_put(self, obj_url, name, source_code, transport=None, kind='FM'):
        """LOCK -> PUT /source/main -> UNLOCK in one stateful session, one CSRF token.

        The function module push, shared with the function-group include write: both
        live under a group, and the generic set_object_source() breaks this lock (see
        set_function_module_source).
        """
        base = f"{self.url}{obj_url}"

        # Stateful session so the lock survives across LOCK -> PUT in the same session.
        prev_sessiontype = self.session.headers.get('X-sap-adt-sessiontype')
        self.session.headers['X-sap-adt-sessiontype'] = 'stateful'
        self.fetch_csrf_token(force_refresh=True)
        csrf = self.csrf_token

        lock_handle = None
        try:
            lock_params = {'_action': 'LOCK', 'accessMode': 'MODIFY'}
            if transport:
                lock_params['corrNr'] = transport   # SAP answers where it will record it
            lock = self.session.post(
                base,
                params=lock_params,
                headers={'X-CSRF-Token': csrf,
                         'Content-Type': 'application/vnd.sap.as+xml',
                         'Accept': ('application/vnd.sap.adt.lock.v1+xml' if kind == 'FM' else
                                    'application/vnd.sap.as+xml;charset=UTF-8;dataname=com.sap.adt.lock.result'),
                         'X-sap-adt-corrNr': transport or ''},
                data='', timeout=self.timeout_default)
            if lock.status_code != 200:
                # Put SAP's own reason in the MESSAGE, not only in response_text.
                # Callers print str(exc), so "FM lock failed" was all anyone saw —
                # and that label covers two unrelated causes: a stale CSRF token
                # (403 "CSRF token validation failed") and a genuine edit lock
                # (403 "user X is already editing"). Hiding the difference sent a
                # whole afternoon hunting locks that did not exist.
                raise SAPADTError(
                    f"{kind} lock failed for {name}: {_adt_reason(lock)}",
                    status_code=lock.status_code,
                    response_text=lock.text[:4000], endpoint=obj_url)
            lock_handle = next(
                (e.text for e in ET.fromstring(lock.text).iter()
                 if e.tag.endswith('LOCK_HANDLE')), None)
            if not lock_handle:
                raise SAPADTError(f"{kind} lock returned no handle for {name}",
                                  status_code=lock.status_code,
                                  response_text=lock.text[:4000], endpoint=obj_url)

            refusal = self.write_lock_refusal(lock.text, transport, name.upper())
            if refusal:
                raise SAPADTError(refusal, status_code=409, endpoint=obj_url)

            put = self.session.put(
                base + '/source/main',
                params={'lockHandle': lock_handle, 'corrNr': transport},
                headers={'X-CSRF-Token': csrf,
                         'Content-Type': 'text/plain; charset=utf-8'},
                data=source_code.encode('utf-8'), timeout=self.timeout_default)
            if put.status_code not in (200, 201):
                raise SAPADTError(f"{kind} source push failed for {name}",
                                  status_code=put.status_code,
                                  response_text=put.text[:4000],
                                  endpoint=obj_url + '/source/main')
        finally:
            if lock_handle:
                try:
                    self.session.post(base, params={'_action': 'UNLOCK',
                                                    'lockHandle': lock_handle},
                                      headers={'X-CSRF-Token': csrf},
                                      timeout=self.timeout_short)
                except Exception:
                    pass
            # Restore prior session type.
            if prev_sessiontype is None:
                self.session.headers.pop('X-sap-adt-sessiontype', None)
            else:
                self.session.headers['X-sap-adt-sessiontype'] = prev_sessiontype


    FM_PROCESSING_TYPES = ('normal', 'rfc', 'update')

    def set_function_module_processing(self, name, function_group, processing_type,
                                       update_task_kind=None, transport=None):
        """Set a module's processing type (normal / rfc / update) on its metadata.

        ADT refuses processingType at create, but takes it on a locked PUT of the
        module's own document, as Eclipse's properties editor writes it (NS4,
        2026-12-15: update and rfc both read back). A module moved without it lands
        as a normal module: CALL FUNCTION ... IN UPDATE TASK and DESTINATION then
        fail at run time, and nothing at activation says so.
        """
        ptype = (processing_type or 'normal').strip().lower()
        if ptype not in self.FM_PROCESSING_TYPES:
            raise SAPValidationError(f"processing type must be one of "
                                     f"{', '.join(self.FM_PROCESSING_TYPES)}, not {processing_type!r}")
        fm_url = (f'/sap/bc/adt/functions/groups/{adt_name(function_group)}'
                  f'/fmodules/{adt_name(name)}')
        base = f"{self.url}{fm_url}"
        doc = self.session.get(base, headers=self._get_headers(
            'application/vnd.sap.adt.functions.fmodules.v3+xml, application/*'),
            timeout=self.timeout_default)
        if doc.status_code != 200:
            raise SAPADTError(f"could not read function module {name}: {_adt_reason(doc)}",
                              status_code=doc.status_code, response_text=doc.text[:2000],
                              endpoint=fm_url)
        ctype = (doc.headers.get('Content-Type') or
                 'application/vnd.sap.adt.functions.fmodules.v3+xml').split(';')[0]
        attrs = f'fmodule:processingType="{ptype}"'
        if ptype == 'update':
            attrs += f' fmodule:updateTaskKind="{update_task_kind or "startImmediate"}"'
        body, n = re.subn(r'fmodule:processingType="[^"]*"'
                          r'(?:\s+fmodule:(?:updateTaskKind|rfcScope|rfcVersion)="[^"]*")*',
                          attrs, doc.text, count=1)
        if not n:
            raise SAPADTError(f"function module {name}: its document carries no processingType",
                              endpoint=fm_url)
        prev = self.session.headers.get('X-sap-adt-sessiontype')
        self.session.headers['X-sap-adt-sessiontype'] = 'stateful'
        self.fetch_csrf_token(force_refresh=True)
        csrf = self.csrf_token
        handle = None
        try:
            params = {'_action': 'LOCK', 'accessMode': 'MODIFY'}
            if transport:
                params['corrNr'] = transport
            lock = self.session.post(base, params=params, headers={
                'X-CSRF-Token': csrf,
                'Accept': 'application/vnd.sap.as+xml;charset=UTF-8;dataname=com.sap.adt.lock.result'},
                timeout=self.timeout_default)
            if lock.status_code == 200:
                handle = next((e.text for e in ET.fromstring(lock.text).iter()
                               if e.tag.endswith('LOCK_HANDLE')), None)
            if not handle:
                raise SAPADTError(f"FM lock failed for {name}: {_adt_reason(lock)}",
                                  status_code=lock.status_code, response_text=lock.text[:2000],
                                  endpoint=fm_url)
            refusal = self.write_lock_refusal(lock.text, transport, name.upper())
            if refusal:
                raise SAPADTError(refusal, status_code=409, endpoint=fm_url)
            put = self.session.put(base, params={'lockHandle': handle, 'corrNr': transport},
                                   headers={'X-CSRF-Token': csrf, 'Content-Type': ctype},
                                   data=body.encode('utf-8'), timeout=self.timeout_default)
            if put.status_code not in (200, 201, 204):
                raise SAPADTError(f"processing type not written for {name}: {_adt_reason(put)}",
                                  status_code=put.status_code, response_text=put.text[:2000],
                                  endpoint=fm_url)
        finally:
            if handle:
                try:
                    self.session.post(base, params={'_action': 'UNLOCK', 'lockHandle': handle},
                                      headers={'X-CSRF-Token': csrf}, timeout=self.timeout_short)
                except Exception:
                    pass
            if prev is None:
                self.session.headers.pop('X-sap-adt-sessiontype', None)
            else:
                self.session.headers['X-sap-adt-sessiontype'] = prev
        back = self.session.get(base, headers=self._get_headers('application/*'),
                                timeout=self.timeout_default)
        got = re.search(r'fmodule:processingType="([^"]*)"', back.text or '')
        if not got or got.group(1) != ptype:
            raise SAPADTError(f"function module {name}: processing type reads back as "
                              f"{got.group(1) if got else 'nothing'}, not {ptype}", endpoint=fm_url)
        return {'success': True, 'processing_type': ptype}

    def set_function_module_source(self, name, function_group, source_code,
                                   transport=None, activate=False):
        """Push the full source of a function module and (optionally) activate it.

        Uses the proven FM push pattern: a tight stateful LOCK -> PUT /source/main ->
        activate -> UNLOCK in ONE session with a single CSRF token. The generic
        set_object_source() is NOT used here — its ETag pre-fetch + transport-approach
        retries break the stateful lock and the PUT fails with 423 InvalidLockHandle
        (verified live in the source template, 2026-06-02).

        Args:
            name: Function module name
            function_group: Parent function group name
            source_code: Full FUNCTION ... ENDFUNCTION source. The interface MUST be
                written as INLINE ABAP clauses (IMPORTING/EXPORTING/CHANGING/TABLES/
                EXCEPTIONS) directly after the FUNCTION line — NOT the SE37-style *"
                comment block, which ADT rejects ("Parameter comment blocks are not
                allowed"). The signature is set from these inline clauses on push, so
                no SE37 signature step is needed. RFC / update processing type:
                set_function_module_processing().
            transport: Transport request (omit / None for a local $TMP object).
            activate: When True, activate the function module after the push.

        Returns:
            dict with success status, object_url and (if activated) activation result
        """
        fg = adt_name(function_group)
        fm = adt_name(name)
        fm_url = f'/sap/bc/adt/functions/groups/{fg}/fmodules/{fm}'
        self._locked_source_put(fm_url, name, source_code, transport, kind='FM')

        out = {'success': True, 'object_url': fm_url,
               'message': f'Function module {name} source pushed'}

        # Activate via activate_object() — its CSRF-retry handles the fresh-token
        # requirement (the in-session token 403s on the activation endpoint).
        if activate:
            out['activation'] = self.activate_object(name.upper(), fm_url)
            act = out['activation']
            out['success'] = bool(act.get('success', True)) if isinstance(act, dict) else True

        return out

    def function_group_include_url(self, name, function_group):
        return (f'/sap/bc/adt/functions/groups/{adt_name(function_group)}'
                f'/includes/{adt_name(name)}')

    def create_function_group_include(self, name, function_group, description,
                                      transport=None):
        """Create an include inside a function group (FUGR/I), e.g. L<FG>F01.

        The group's TOP and UXX come with the group; every other include of the
        group (F01, I01, O01, a second TOP-like data include) has to be created
        here before its source can be written. An existing one is success and is
        not posted again.
        """
        fg = adt_name(function_group)
        url = self.function_group_include_url(name, function_group)
        probe = self.session.get(f"{self.url}{url}", headers=self._get_headers('application/*'),
                                 timeout=self.timeout_short)
        if probe.status_code == 200:
            return {'success': True, 'object_url': url, 'created': False}
        desc = (description or name).replace('&', '&amp;').replace('"', '&quot;') \
            .replace('<', '&lt;').replace('>', '&gt;')
        body = (f'<?xml version="1.0" encoding="UTF-8"?>'
                f'<finclude:abapFunctionGroupInclude '
                f'xmlns:finclude="http://www.sap.com/adt/functions/fincludes" '
                f'xmlns:adtcore="http://www.sap.com/adt/core" '
                f'adtcore:description="{desc}" adtcore:name="{name.upper()}" '
                f'adtcore:type="FUGR/I">'
                f'<adtcore:containerRef adtcore:name="{function_group.upper()}" '
                f'adtcore:type="FUGR/F" adtcore:uri="/sap/bc/adt/functions/groups/{fg}"/>'
                f'</finclude:abapFunctionGroupInclude>')
        headers = self._get_headers('application/*',
                                    'application/vnd.sap.adt.functions.fincludes.v2+xml')
        response = self._request_with_csrf_retry(
            'post', f"{self.url}/sap/bc/adt/functions/groups/{fg}/includes",
            headers=headers, data=body.encode('utf-8'),
            params={'corrNr': transport} if transport else {},
            timeout=self.timeout_default)
        if response.status_code in (200, 201):
            return {'success': True, 'object_url': url, 'created': True}
        if 'AlreadyExists' in response.text and response.status_code in (400, 405, 409):
            return {'success': True, 'object_url': url, 'created': False}
        raise SAPADTError(f"Could not create include {name.upper()} in {function_group.upper()}: "
                          f"{_adt_reason(response)}", status_code=response.status_code,
                          response_text=response.text[:4000], endpoint=url)

    def set_function_group_include_source(self, name, function_group, source_code,
                                          transport=None):
        """Write a function-group include's source (lock, PUT, unlock)."""
        url = self.function_group_include_url(name, function_group)
        self._locked_source_put(url, name, source_code, transport, kind='Include')
        return {'success': True, 'object_url': url,
                'message': f'Include {name.upper()} source pushed'}

    def where_used(self, object_url):
        """Find where an object is used (Where-Used List)

        Args:
            object_url: Object URL (e.g., '/sap/bc/adt/oo/classes/zcl_my_class')

        Returns:
            list of dicts with 'name', 'type', 'uri', 'description'
        """
        headers = self._get_headers('application/*')
        headers['Content-Type'] = 'application/*'

        # URI goes as query parameter, XML body contains empty affectedObjects
        body = '''<?xml version="1.0" encoding="ASCII"?>
<usagereferences:usageReferenceRequest xmlns:usagereferences="http://www.sap.com/adt/ris/usageReferences">
  <usagereferences:affectedObjects/>
</usagereferences:usageReferenceRequest>'''

        response = self._request_with_csrf_retry(
            'post',
            f"{self.url}/sap/bc/adt/repository/informationsystem/usageReferences",
            headers=headers,
            params={'uri': object_url},
            data=body.encode('utf-8')
        )

        if response.status_code != 200:
            raise SAPADTError(
                "Where-used search failed",
                status_code=response.status_code,
                response_text=response.text[:4000]
            )

        self._require_xml_answer(response, "Where-used search")
        return parse_usage_references(response.text)

    def include_main_programs(self, include_name):
        """The programs / function groups an include belongs to (SE38 'main program')."""
        response = self._stateless_request(
            'get', f"{self.url}/sap/bc/adt/programs/includes/{adt_name(include_name)}/mainprograms",
            headers=self._get_headers('application/vnd.sap.adt.programs.includes.mainprograms+xml, application/xml'))
        if response.status_code != 200:
            raise SAPADTError("Main program lookup failed", status_code=response.status_code,
                              response_text=response.text[:4000])
        self._require_xml_answer(response, "Main program lookup")
        return parse_main_programs(response.text)

    def deletion_check(self, object_url):
        """Ask SAP whether an object can be deleted (what Eclipse asks before Delete).

        Changes nothing. Returns parse_deletion_check's dict, or None when SAP said
        nothing about the object.
        """
        headers = self._get_headers('application/vnd.sap.adt.deletion.check.response.v1+xml, application/xml')
        headers['Content-Type'] = 'application/vnd.sap.adt.deletion.check.request.v1+xml'
        response = self._request_with_csrf_retry(
            'post', f"{self.url}/sap/bc/adt/deletion/check", headers=headers,
            data=deletion_check_body(object_url).encode('utf-8'))
        if response.status_code != 200:
            raise SAPADTError("Deletion check failed", status_code=response.status_code,
                              response_text=response.text[:4000])
        return parse_deletion_check(response.text)

    def read_text_elements(self, kind, name, part):
        """One part of an object's text pool, as SAP's raw text (see TEXT_ELEMENT_CT)."""
        url = f"{text_elements_url(kind, name)}/source/{part}"
        response = self._stateless_request('get', f"{self.url}{url}",
                                           headers=self._get_headers(TEXT_ELEMENT_CT[part]))
        if response.status_code != 200:
            raise SAPADTError(f"Text elements ({part}) could not be read",
                              status_code=response.status_code, response_text=response.text[:2000])
        return response.text

    def write_text_elements(self, kind, name, part, text, transport=None):
        """Replace one part of a text pool: lock the pool, PUT, unlock, activate the pool.

        The pool has its own lock, separate from the program's. The PUT takes the
        part's media type as both Content-Type and Accept (SAP answers 400 otherwise).
        The object's request comes from `transport`, else from the lock's CORRNR;
        a transportable object with neither is refused rather than given a ghost
        request. Wire format and order follow ARC-1 1.10.1 adt/text-elements.js
        (MIT, Copyright (c) 2025-2026 Alice Vinogradova and contributors).
        """
        obj = text_elements_url(kind, name)
        before = self.read_text_elements(kind, name, part)
        headers = self._get_headers(
            'application/vnd.sap.as+xml;charset=UTF-8;dataname=com.sap.adt.lock.result;q=0.8, '
            'application/vnd.sap.as+xml;charset=UTF-8;dataname=com.sap.adt.lock.result2;q=0.9')
        headers['X-sap-adt-sessiontype'] = 'stateful'
        lock = self._request_with_csrf_retry('post', f"{self.url}{obj}", headers=headers,
                                             params={'_action': 'LOCK', 'accessMode': 'MODIFY'})
        info = parse_lock_result(lock.text)
        if lock.status_code != 200 or not info.get('handle'):
            owner = parse_enqueue_owner(lock.text)
            raise SAPADTError(f"Text pool of {name} could not be locked"
                              + (f" (held by {owner})" if owner else ''),
                              status_code=lock.status_code, response_text=lock.text[:2000])
        corr = (transport or '').strip() or info.get('corrnr', '')
        try:
            if not corr and not info.get('local'):
                raise SAPADTError(f"{name} is transportable and no request was given or found: "
                                  "pass transport=", status_code=400)
            params = {'lockHandle': info['handle']}
            if corr:
                params['corrNr'] = corr
            put_headers = self._get_headers(TEXT_ELEMENT_CT[part])
            put_headers['Content-Type'] = TEXT_ELEMENT_CT[part] + '; charset=utf-8'
            put_headers['X-sap-adt-sessiontype'] = 'stateful'
            put = self._request_with_csrf_retry(
                'put', f"{self.url}{obj}/source/{part}", headers=put_headers, params=params,
                data=text.encode('utf-8'))
            if put.status_code not in (200, 201, 204):
                raise SAPADTError(f"Text elements ({part}) were not saved",
                                  status_code=put.status_code, response_text=put.text[:2000])
        finally:
            try:
                self.unlock_object(obj, info['handle'])
            except Exception:
                pass
        activation = self.activate_object(name.upper(), obj)
        after = self.read_text_elements(kind, name, part)
        return {'transport': corr or None, 'activation': activation,
                'before': before, 'after': after}

    def set_description(self, object_url, name, description, transport=None):
        """Change an existing object's short description (TRDIRT, TFTIT, DD02T ...).

        The object's own metadata is read, its root adtcore:description replaced,
        and the same document PUT back under a lock with the media type SAP served
        it in -- what Eclipse's Properties view does. SAP keeps the change in the
        inactive version, so the object is activated afterwards (NS4, 2026-12-14:
        TRDIRT kept the old text until the activation). Returns {transport,
        before, after, activation}.
        """
        get_headers = self._get_headers('*/*')
        got = self._request_with_csrf_retry('get', f"{self.url}{object_url}", headers=get_headers)
        if got.status_code != 200:
            raise SAPADTError(f"{name} could not be read", status_code=got.status_code,
                              response_text=got.text[:2000])
        media = (got.headers.get('Content-Type') or '').split(';')[0].strip()
        found = re.search(r'adtcore:description="([^"]*)"', got.text)
        if not media or not found:
            raise SAPADTError(f"{name}: SAP served no description to change ({media or 'no media type'})",
                              status_code=got.status_code)
        before = html.unescape(found.group(1))
        if before == description:
            # Nothing to change: no lock, no save, no activation. A transfer asks
            # this for every object it deploys, most of which are already right.
            return {'transport': None, 'activation': {'success': True},
                    'before': before, 'after': before, 'unchanged': True}
        new_attr = 'adtcore:description="%s"' % xml_escape(description, {'"': '&quot;'})
        body = got.text[:found.start()] + new_attr + got.text[found.end():]
        headers = self._get_headers(
            'application/vnd.sap.as+xml;charset=UTF-8;dataname=com.sap.adt.lock.result;q=0.8, '
            'application/vnd.sap.as+xml;charset=UTF-8;dataname=com.sap.adt.lock.result2;q=0.9')
        headers['X-sap-adt-sessiontype'] = 'stateful'
        lock = self._request_with_csrf_retry('post', f"{self.url}{object_url}", headers=headers,
                                             params={'_action': 'LOCK', 'accessMode': 'MODIFY'})
        info = parse_lock_result(lock.text)
        if lock.status_code != 200 or not info.get('handle'):
            owner = parse_enqueue_owner(lock.text)
            raise SAPADTError(f"{name} could not be locked" + (f" (held by {owner})" if owner else ''),
                              status_code=lock.status_code, response_text=lock.text[:2000])
        corr = (transport or '').strip() or info.get('corrnr', '')
        try:
            if not corr and not info.get('local'):
                raise SAPADTError(f"{name} is transportable and no request was given or found: "
                                  "pass transport=", status_code=400)
            params = {'lockHandle': info['handle']}
            if corr:
                params['corrNr'] = corr
            put_headers = self._get_headers(media)
            put_headers['Content-Type'] = media + '; charset=utf-8'
            put_headers['X-sap-adt-sessiontype'] = 'stateful'
            put = self._request_with_csrf_retry('put', f"{self.url}{object_url}", headers=put_headers,
                                                params=params, data=body.encode('utf-8'))
            if put.status_code not in (200, 201, 204):
                raise SAPADTError(f"{name}: the description was not saved",
                                  status_code=put.status_code, response_text=put.text[:2000])
        finally:
            try:
                self.unlock_object(object_url, info['handle'])
            except Exception:
                pass
        activation = self.activate_object(name.upper(), object_url)
        again = self._request_with_csrf_retry('get', f"{self.url}{object_url}", headers=get_headers)
        now = re.search(r'adtcore:description="([^"]*)"', again.text or '')
        return {'transport': corr or None, 'activation': activation, 'before': before,
                'after': html.unescape(now.group(1)) if now else None}

    def usage_snippets(self, identifiers):
        """Line positions and code lines for where-used entries.

        identifiers: the `object_identifier` values `where_used` returned. SAP takes at
        most ten per request, so they go in batches. Returns {identifier: [position]}.
        """
        out = {}
        ids = [i for i in identifiers if i]
        for k in range(0, len(ids), USAGE_SNIPPET_BATCH):
            response = self._request_with_csrf_retry(
                'post',
                f"{self.url}/sap/bc/adt/repository/informationsystem/usageSnippets",
                headers={**self._get_headers(
                    'application/vnd.sap.adt.repository.usagesnippets.result.v1+xml'),
                    'Content-Type': 'application/vnd.sap.adt.repository.usagesnippets.request.v1+xml'},
                data=usage_snippet_body(ids[k:k + USAGE_SNIPPET_BATCH]).encode('utf-8'),
            )
            if response.status_code != 200:
                raise SAPADTError(
                    "Where-used positions failed",
                    status_code=response.status_code,
                    response_text=response.text[:4000]
                )
            self._require_xml_answer(response, "Where-used positions")
            out.update(parse_usage_snippets(response.text))
        return out

    def pretty_print(self, object_url, source):
        """Format ABAP source code using SAP Pretty Printer

        Args:
            object_url: Object URL for context (unused by API but kept for interface)
            source: ABAP source code to format

        Returns:
            Formatted source code string
        """
        headers = self._get_headers(
            'text/plain',
            'text/plain'
        )
        headers['Content-Type'] = 'text/plain; charset=utf-8'

        response = self._request_with_csrf_retry(
            'post',
            f"{self.url}/sap/bc/adt/abapsource/prettyprinter",
            headers=headers,
            data=source.encode('utf-8')
        )

        if response.status_code != 200:
            raise SAPADTError(
                "Pretty printer failed",
                status_code=response.status_code,
                response_text=response.text[:4000]
            )

        return response.text

    def run_atc_check(self, object_url, variant='DEFAULT', max_verdicts=100, include_exempted=False):
        """Run ATC (ABAP Test Cockpit) check - 3-step workflow

        Args:
            object_url: Object URL to check
            variant: ATC check variant name
            max_verdicts: Maximum number of findings to return

        Returns:
            dict with 'findings' list, each containing 'priority', 'message', 'location', 'checkId',
            and 'truncated': True when max_verdicts was reached (then 'message' says so)
        """
        # Step 1: Create worklist with check variant
        headers1 = self._get_headers('text/plain')
        response1 = self._request_with_csrf_retry(
            'post',
            f"{self.url}/sap/bc/adt/atc/worklists",
            headers=headers1,
            params={'checkVariant': variant}
        )

        if response1.status_code not in [200, 201]:
            raise SAPADTError(
                "ATC worklist creation failed",
                status_code=response1.status_code,
                response_text=response1.text[:4000]
            )

        worklist_id = response1.text.strip()
        if not worklist_id:
            raise SAPADTError("ATC worklist creation returned empty ID")

        self._debug(f"ATC worklist created: {worklist_id}")

        # Step 2: Create ATC run with the worklist ID
        run_xml = f'''<?xml version="1.0" encoding="UTF-8"?>
<atc:run maximumVerdicts="{max_verdicts}" xmlns:atc="http://www.sap.com/adt/atc">
  <objectSets xmlns:adtcore="http://www.sap.com/adt/core">
    <objectSet kind="inclusive">
      <adtcore:objectReferences>
        <adtcore:objectReference adtcore:uri="{object_url}"/>
      </adtcore:objectReferences>
    </objectSet>
  </objectSets>
</atc:run>'''

        headers2 = self._get_headers(
            'application/xml',
            'application/xml'
        )

        response2 = self._request_with_csrf_retry(
            'post',
            f"{self.url}/sap/bc/adt/atc/runs",
            headers=headers2,
            params={'worklistId': worklist_id},
            data=run_xml.encode('utf-8'),
            timeout=self.timeout_atc,
        )

        if response2.status_code not in [200, 201]:
            raise SAPADTError(
                "ATC run creation failed",
                status_code=response2.status_code,
                response_text=response2.text[:4000]
            )

        # Extract result worklist ID from run response
        result_worklist_id = worklist_id
        try:
            root = ET.fromstring(response2.text)
            for elem in root.iter():
                wl_id = elem.get('worklistId', '') or elem.get('id', '')
                if wl_id:
                    result_worklist_id = wl_id
                    break
        except ET.ParseError:  # audit: empty-ok the worklist id falls back to the one just created
            pass

        self._debug(f"ATC run completed, result worklist: {result_worklist_id}")

        # Step 3: Get ATC results from worklist
        headers3 = self._get_headers('application/atc.worklist.v1+xml')
        response3 = self._request_with_csrf_retry(
            'get',
            f"{self.url}/sap/bc/adt/atc/worklists/{result_worklist_id}",
            headers=headers3,
            # true also returns findings with a requested or approved exemption: the default
            # view hides them, and a count without them reads as fixed what was only waved
            # through (customer DEV, 2026-12-12).
            params={'includeExemptedFindings': 'true' if include_exempted else 'false'}
        )

        if response3.status_code != 200:
            # Fallback: try with generic application/xml
            headers3b = self._get_headers('application/xml')
            response3 = self._request_with_csrf_retry(
                'get',
                f"{self.url}/sap/bc/adt/atc/worklists/{result_worklist_id}",
                headers=headers3b,
                params={'includeExemptedFindings': 'true' if include_exempted else 'false'}
            )
            if response3.status_code != 200:
                raise SAPADTError(
                    "ATC results retrieval failed",
                    status_code=response3.status_code,
                    response_text=response3.text[:4000]
                )

        # Parse findings - attributes are namespaced, strip namespace prefixes
        findings = []
        try:
            root2 = ET.fromstring(response3.text)
            for finding in root2.iter():
                tag = finding.tag.split('}')[-1] if '}' in finding.tag else finding.tag
                if tag == 'finding':
                    # Strip namespace from attribute keys for reliable access
                    attrs = {k.split('}')[-1] if '}' in k else k: v
                             for k, v in finding.attrib.items()}
                    findings.append({
                        'priority': attrs.get('priority', ''),
                        'message': attrs.get('messageTitle', '') or attrs.get('message', ''),
                        'location': attrs.get('location', '') or attrs.get('uri', ''),
                        'checkId': attrs.get('checkId', '') or attrs.get('checkTitle', ''),
                        **({'exemption': {k: v for k, v in attrs.items() if k.lower().startswith('exempt')}}
                           if include_exempted and any(k.lower().startswith('exempt') for k in attrs) else {})
                    })
        except ET.ParseError:
            # Read as "no findings" this would pass a gate on code nobody checked.
            raise SAPADTError("ATC results could not be read (not ADT XML) -- this is not a "
                              "clean result", status_code=response3.status_code,
                              response_text=response3.text[:2000]) from None

        result = {'findings': findings, 'truncated': len(findings) >= max_verdicts}
        if result['truncated']:
            result['message'] = (f"SAP was asked for at most {max_verdicts} findings and returned "
                                 f"{len(findings)}: there may be more. Do not read this number as "
                                 "the whole; fix these and run ATC again.")
        return result

    def run_unit_tests(self, object_url, coverage=False):
        """Execute ABAP Unit tests for an object (abapunit testruns) — READ-ONLY.

        THIS EXECUTES ABAP CODE on the SAP system (runs the object's test classes).
        It writes nothing to the CTS/transport system (no source change, no lock, no
        activation) but it is NOT a passive read like syntax_check — SAP actually
        runs the tests.

        Args:
            object_url: Object URL (e.g. '/sap/bc/adt/oo/classes/zcl_my_class')
            coverage: Request a code-coverage measurement for the run (best-effort;
                      degrades silently to coverage=None if the follow-up coverage
                      request fails or the response has no valid aggregate)

        Returns:
            dict: {
                'passed': int, 'failed': int, 'errors': int, 'duration': float,
                'alerts': [{'kind','severity','title','message','location','level'}...],
                'skipped_classes': [{'name','risk_level'}...], 'warning': str | None,
                'unreadable': str | None,
                'coverage': {'statement'|'branch'|'procedure': {'executed','total','percent'}} | None
            }
        """
        body = f'''<?xml version="1.0" encoding="UTF-8"?>
<aunit:runConfiguration xmlns:aunit="http://www.sap.com/adt/aunit">
  <external>
    <coverage active="{'true' if coverage else 'false'}"/>
  </external>
  <options>
    <uriType value="semantic"/>
    <testDeterminationStrategy sameProgram="true" assignedTests="false" publicApi="false"/>
    <testRiskLevels harmless="true" dangerous="true" critical="true"/>
    <testDurations short="true" medium="true" long="true"/>
  </options>
  <adtcore:objectSets xmlns:adtcore="http://www.sap.com/adt/core">
    <objectSet kind="inclusive">
      <adtcore:objectReferences>
        <adtcore:objectReference adtcore:uri="{object_url}"/>
      </adtcore:objectReferences>
    </objectSet>
  </adtcore:objectSets>
</aunit:runConfiguration>'''

        headers = self._get_headers(
            'application/vnd.sap.adt.abapunit.testruns.result.v2+xml',
            'application/vnd.sap.adt.abapunit.testruns.config.v4+xml'
        )

        response = self._request_with_csrf_retry(
            'post',
            f"{self.url}/sap/bc/adt/abapunit/testruns",
            headers=headers,
            data=body.encode('utf-8')
        )

        if response.status_code != 200:
            raise SAPADTError(
                "ABAP Unit test run failed",
                status_code=response.status_code,
                response_text=response.text[:4000]
            )

        result = _parse_aunit_run_result(response.text)

        result['coverage'] = None
        if coverage and result.get('coverage_uri'):
            try:
                result['coverage'] = self._get_coverage_measurement(result['coverage_uri'], object_url)
            except Exception as exc:
                self._debug(f"[DEBUG] Coverage measurement fetch failed (non-fatal): {exc}")
                result['coverage'] = None

        return result

    def _get_coverage_measurement(self, measurement_uri, object_url):
        """Fetch the statement/branch/procedure coverage aggregate for a completed
        AUnit run with coverage=true. Best-effort: returns None (never raises past
        this function on a parse/shape problem) if no valid aggregate is found.

        Args:
            measurement_uri: The coverage measurement URI returned inside the
                              testruns result (<external><coverage uri="..."/>)
            object_url: Same object URL the test run targeted
        """
        query = f'''<?xml version="1.0" encoding="UTF-8"?>
<cov:query xmlns:cov="http://www.sap.com/adt/cov">
  <adtcore:objectSets xmlns:adtcore="http://www.sap.com/adt/core">
    <objectSet kind="inclusive">
      <adtcore:objectReferences>
        <adtcore:objectReference adtcore:uri="{object_url}"/>
      </adtcore:objectReferences>
    </objectSet>
  </adtcore:objectSets>
</cov:query>'''
        headers = self._get_headers('application/xml', 'application/xml')
        full_url = measurement_uri if measurement_uri.startswith('http') else f"{self.url}{measurement_uri}"
        response = self.session.post(
            full_url,
            headers=headers,
            data=query.encode('utf-8'),
            timeout=self.timeout_default
        )
        if response.status_code != 200:
            return None
        return _parse_coverage_measurement(response.text)

    def code_search(self, query, max_results=50, object_type=None, package_name=None):
        """Full-text search over ABAP source CODE (statements/string literals),
        system-wide — READ-ONLY. NOT an object-name search (use search_objects for
        that): this looks INSIDE source code for the given text.

        GET /sap/bc/adt/repository/informationsystem/textSearch

        Args:
            query: Search string
            max_results: Maximum number of matches to return
            object_type: Optional object type filter (e.g. 'CLAS', 'PROG')
            package_name: Optional package filter

        Returns:
            dict: {'results': [{'uri','name','type','description',
                                 'matches':[{'line','snippet'}...]}...]}

        Raises:
            SAPADTError with status_code set on any non-200 response. Callers should
            classify 401/403/404/500/501 via classify_text_search_error() — those
            codes mean "not available here", not a real failure.
        """
        params = {'searchString': query, 'maxResults': max_results}
        if object_type:
            params['objectType'] = object_type
        if package_name:
            params['packageName'] = package_name

        headers = self._get_headers('application/xml')

        response = self.session.get(
            f"{self.url}/sap/bc/adt/repository/informationsystem/textSearch",
            headers=headers,
            params=params,
            timeout=self.timeout_short
        )

        if response.status_code != 200:
            raise SAPADTError(
                "Source code search failed",
                status_code=response.status_code,
                response_text=response.text[:4000]
            )

        self._require_xml_answer(response, "Source code search")
        return {'results': _parse_code_search_results(response.text)}

    def get_inactive_objects(self):
        """Get list of inactive objects for current user

        Returns:
            list of dicts with 'name', 'type', 'uri', 'user'
        """
        headers = self._get_headers(
            'application/vnd.sap.adt.inactivectsobjects.v1+xml, application/xml;q=0.8'
        )

        response = self._request_with_csrf_retry(
            'get',
            f"{self.url}/sap/bc/adt/activation/inactiveobjects",
            headers=headers
        )

        if response.status_code != 200:
            raise SAPADTError(
                "Failed to get inactive objects",
                status_code=response.status_code,
                response_text=response.text[:4000]
            )

        results = []
        try:
            root = ET.fromstring(response.text)
            for elem in root.iter():
                name = elem.get('{http://www.sap.com/adt/core}name', '') or elem.get('name', '')
                obj_type = elem.get('{http://www.sap.com/adt/core}type', '') or elem.get('type', '')
                uri = elem.get('{http://www.sap.com/adt/core}uri', '') or elem.get('uri', '')
                user = elem.get('user', '') or elem.get('{http://www.sap.com/adt/core}responsibleUser', '')
                # The feed groups objects under their request and task nodes (type
                # "/RQ"); those are containers, not inactive objects.
                if name and (obj_type or uri) and obj_type != '/RQ':
                    results.append({
                        'name': name,
                        'type': obj_type,
                        'uri': uri,
                        'user': user
                    })
        except ET.ParseError:
            # An unparseable 200 (an HTML login page, a proxy error) is not "nothing is
            # inactive" -- the activation guidance would be built on it.
            raise SAPADTError("Inactive-object list could not be read (not ADT XML)",
                              status_code=response.status_code,
                              response_text=response.text[:2000]) from None

        return results

    def get_system_info(self):
        """Get SAP system information via ADT discovery

        Returns:
            dict with system properties including SID, available services
        """
        info = {
            'connection_url': self.url,
            'client': self.client,
            'user': self.user,
            'language': self.language
        }

        # Extract system ID from session cookies (sap-contextid contains SID)
        import urllib.parse
        for cookie in self.session.cookies:
            if cookie.name == 'sap-contextid':
                decoded = urllib.parse.unquote(cookie.value)
                # Format: SID:ANON:Fiori2Dev_FID_00:...
                parts = decoded.split(':')
                if len(parts) >= 3:
                    sid_part = parts[2]  # e.g. 'Fiori2Dev_FID_00'
                    sid_tokens = sid_part.split('_')
                    if len(sid_tokens) >= 2:
                        info['system_id'] = sid_tokens[-2]

        # Fetch discovery document for available services catalog
        try:
            headers = self._get_headers('application/atomsvc+xml')
            headers['Accept'] = 'application/atomsvc+xml'
            response = self._request_with_csrf_retry(
                'get',
                f"{self.url}/sap/bc/adt/discovery",
                headers=headers
            )
            if response.status_code == 200:
                root = ET.fromstring(response.text)
                services = []
                for elem in root.iter():
                    tag = elem.tag.split('}')[-1] if '}' in elem.tag else elem.tag
                    if tag == 'collection':
                        href = elem.get('href', '')
                        title = ''
                        for child in elem:
                            child_tag = child.tag.split('}')[-1] if '}' in child.tag else child.tag
                            if child_tag == 'title' and child.text:
                                title = child.text
                                break
                        if href:
                            services.append({'href': href, 'title': title})
                info['available_services'] = services
                info['service_count'] = len(services)
        except Exception:  # audit: empty-ok partial info; None = error, printed
            pass

        return info

    def create_metadata_extension(self, name, source, description, package_name, transport=None):
        """Create a CDS Metadata Extension (DDLX)

        Args:
            name: Metadata extension name
            source: DDLX source code
            description: Description text
            package_name: Package name
            transport: Transport request number

        Returns:
            dict with success status
        """
        self._validate_object_name(name, 'Metadata Extension')
        self._validate_package_name(package_name)
        self._validate_transport(transport)

        if not self.csrf_token:
            self.fetch_csrf_token()

        ddlx_xml = f'''<?xml version="1.0" encoding="UTF-8"?>
<ddlx:ddlxSource xmlns:ddlx="http://www.sap.com/adt/ddic/ddlxsources"
                xmlns:adtcore="http://www.sap.com/adt/core"
                  adtcore:name="{name.upper()}"
                  adtcore:description="{self._xml_escape(description)}"
                  adtcore:masterLanguage="{self.language}">
  <adtcore:packageRef adtcore:uri="/sap/bc/adt/packages/{adt_name(package_name)}"
                      adtcore:type="DEVC/K"
                      adtcore:name="{package_name.upper()}"/>
</ddlx:ddlxSource>'''

        headers = self._get_headers(
            # Media type taken from /sap/bc/adt/discovery for this collection;
            # 'ddlxSource+xml' answers 415.
            'application/vnd.sap.adt.ddic.ddlx.v1+xml',
            'application/vnd.sap.adt.ddic.ddlx.v1+xml'
        )

        params = {}
        if transport:
            params['corrNr'] = transport

        # Through _request_with_csrf_retry, not session.post: a bare POST here
        # dies on a stale cached token with a flat 403 and no recovery. That
        # helper refreshes the token AND writes it back into these headers --
        # the half _retry_request's closure form cannot do.
        response = self._request_with_csrf_retry(
            'post',
            f"{self.url}/sap/bc/adt/ddic/ddlx/sources",
            headers=headers,
            data=ddlx_xml.encode('utf-8'),
            params=params,
            timeout=self.timeout_default
        )

        if response.status_code not in [200, 201]:
            raise SAPADTError(
                f"Failed to create metadata extension",
                status_code=response.status_code,
                response_text=response.text[:4000]
            )

        object_url = f'/sap/bc/adt/ddic/ddlx/sources/{adt_name(name)}'

        # The shell exists but the OBJECT is the source. Swallowing an upload
        # failure here and returning success anyway ships an empty metadata extension that
        # reports as created -- the exact class of lie the engine repair exists to
        # remove. Fatal, and named.
        # Upload the source (pass transport so SAP registers write under correct CTS entry)
        source_error = None
        try:
            self.set_object_source(f"{object_url}/source/main", source, lock_handle=None, transport=transport)
        except Exception as e:
            source_error = str(e)
            if self.debug_enabled:
                self._debug(f"[DEBUG] DDLX source upload failed: {e}")

        return {
            'success': source_error is None,
            'source_uploaded': source_error is None,
            'error': source_error or '',
            'object_url': object_url,
            'message': f'Metadata extension {name} created'
        }

    def create_access_control(self, name, source, description, package_name, transport=None):
        """Create a CDS Access Control (DCL)

        Args:
            name: Access control name
            source: DCL source code
            description: Description text
            package_name: Package name
            transport: Transport request number

        Returns:
            dict with success status
        """
        self._validate_object_name(name, 'Access Control')
        self._validate_package_name(package_name)
        self._validate_transport(transport)

        if not self.csrf_token:
            self.fetch_csrf_token()

        dcl_xml = f'''<?xml version="1.0" encoding="UTF-8"?>
<acm:dclSource xmlns:acm="http://www.sap.com/adt/acm/dclsources"
               xmlns:adtcore="http://www.sap.com/adt/core"
               adtcore:name="{name.upper()}"
               adtcore:description="{self._xml_escape(description)}"
               adtcore:masterLanguage="{self.language}">
  <adtcore:packageRef adtcore:uri="/sap/bc/adt/packages/{adt_name(package_name)}"
                      adtcore:type="DEVC/K"
                      adtcore:name="{package_name.upper()}"/>
</acm:dclSource>'''

        headers = self._get_headers(
            # Discovery calls it dclSource+xml -- no 'acm' segment, though the
            # collection lives under /acm/. The 'acm.' form answers 415.
            'application/vnd.sap.adt.dclSource+xml',
            'application/vnd.sap.adt.dclSource+xml'
        )

        params = {}
        if transport:
            params['corrNr'] = transport

        # Through _request_with_csrf_retry, not session.post: a bare POST here
        # dies on a stale cached token with a flat 403 and no recovery. That
        # helper refreshes the token AND writes it back into these headers --
        # the half _retry_request's closure form cannot do.
        response = self._request_with_csrf_retry(
            'post',
            f"{self.url}/sap/bc/adt/acm/dcl/sources",
            headers=headers,
            data=dcl_xml.encode('utf-8'),
            params=params,
            timeout=self.timeout_default
        )

        if response.status_code not in [200, 201]:
            raise SAPADTError(
                f"Failed to create access control",
                status_code=response.status_code,
                response_text=response.text[:4000]
            )

        object_url = f'/sap/bc/adt/acm/dcl/sources/{adt_name(name)}'

        # The shell exists but the OBJECT is the source. Swallowing an upload
        # failure here and returning success anyway ships an empty access control that
        # reports as created -- the exact class of lie the engine repair exists to
        # remove. Fatal, and named.
        # Upload the source (pass transport so SAP registers write under correct CTS entry)
        source_error = None
        try:
            self.set_object_source(f"{object_url}/source/main", source, lock_handle=None, transport=transport)
        except Exception as e:
            source_error = str(e)
            if self.debug_enabled:
                self._debug(f"[DEBUG] DCL source upload failed: {e}")

        return {
            'success': source_error is None,
            'source_uploaded': source_error is None,
            'error': source_error or '',
            'object_url': object_url,
            'message': f'Access control {name} created'
        }

    def create_behavior_definition(self, name, root_entity, package_name, source,
                                   description='', transport='', activate=True):
        """Create an ABAP Behavior Definition (BDEF) from its source.

        The shell comes from create_source_object_shell, which already holds the
        path, media type and root element for this type in SOURCE_SHELL_KINDS.
        The bespoke document this used to build was wrong in four separate ways
        (endpoint, CSRF handling, media type, root element), each discovered one
        HTTP status at a time; there is no reason for a fifth hand-rolled XML
        document in this file when a correct one already exists.

        `implementation_type` is gone with it. It only fed the generated starter
        body, and a caller creating a BDEF has the body -- so `source` is now
        required rather than optional.

        Args:
            name: Behavior Definition name (e.g. 'ZI_MY_BDEF')
            root_entity: the root entity the behaviour is defined for. Checked
                         against the source rather than sent to SAP: the binding
                         lives in `define behavior for <entity>`, and a mismatch
                         between what the caller believes and what the source says
                         surfaces at activation as something far less obvious.
            package_name: Package name
            source: BDEF source code (required)
            description: Description text
            transport: Transport request number
            activate: Activate after the source lands

        Returns:
            dict with success / source_uploaded / activated / error
        """
        self._validate_object_name(name, 'Behavior Definition')
        self._validate_package_name(package_name)

        if not source or not str(source).strip():
            raise SAPValidationError(
                "BDEF source is required (implementation_type generation was removed)",
                field='source'
            )

        if root_entity:
            declared = re.search(r'DEFINE\s+BEHAVIOR\s+FOR\s+([A-Z0-9_/]+)',
                                 str(source).upper())
            if declared and declared.group(1) != root_entity.upper():
                raise SAPValidationError(
                    "root_entity is %s but the source defines behavior for %s"
                    % (root_entity.upper(), declared.group(1)),
                    field='root_entity'
                )

        shell = self.create_source_object_shell(
            name=name, kind='behaviordefinition',
            description=description or name,
            package_name=package_name, transport=transport or None)
        if not (shell or {}).get('success'):
            raise SAPADTError(
                "Failed to create behavior definition shell: %s"
                % (shell or {}).get('message', 'no detail'))

        object_url = shell.get('object_url') or \
            f'/sap/bc/adt/bo/behaviordefinitions/{adt_name(name)}'

        # Upload source if provided. A swallowed failure here returns an empty
        # object reported as created; the source IS the object, so this is fatal.
        source_error = None
        if source:
            try:
                self.set_object_source(f"{object_url}/source/main", source, lock_handle=None, transport=transport)
            except Exception as e:
                source_error = str(e)
                if self.debug_enabled:
                    self._debug(f"[DEBUG] BDEF source upload failed: {e}")

        # Activation is reported, not swallowed, but it is NOT fatal: a behaviour
        # object over dependencies that are still inactive legitimately fails to
        # activate, and the fix is to activate them, not to recreate this.
        activated, activation_error = None, None
        if activate and source_error is None:
            try:
                activated, activation_error = _activation_outcome(
                    self.activate_object(name.upper(), object_url))
            except Exception as e:
                activated = False
                activation_error = str(e)
                if self.debug_enabled:
                    self._debug(f"[DEBUG] BDEF activation failed: {e}")

        return {
            'success': source_error is None,
            'source_uploaded': source_error is None,
            'activated': activated,
            'error': source_error or '',
            'activation_error': activation_error or '',
            'object_url': object_url,
            'name': name.upper(),
            'message': f'Behavior definition {name} created'
        }

    CLASS_INCLUDES = ('definitions', 'implementations', 'macros', 'testclasses')

    def write_class_include(self, class_name, include, source, transport, local=False):
        """Write one class-local include: local types, a RAP behaviour pool's handler
        classes (`implementations`), macros, or ABAP Unit test classes (`testclasses`).

        `source/main` is the global class only, so none of these can go through the
        normal push. Sequence, in ONE stateful session sharing one lock on the class:
        lock -> probe the include -> POST an empty one if it does not exist yet -> PUT
        the source -> unlock. A fresh class has no `testclasses`; a PUT there answers
        HTTP 500 "does not have any inactive version", and a POST without the lock
        answers 423, which is why create and write must share the lock.

        The class stays inactive; activate it afterwards. `transport` is required --
        creating an include makes a new sub-object CTS must record -- unless `local`
        says the class is in a local package ($TMP), which has no transport. The caller
        decides `local` from TADIR, never from an empty argument.
        """
        include = (include or '').lower()
        if include not in self.CLASS_INCLUDES:
            raise SAPValidationError(
                f"Unknown class include '{include}'. One of: {', '.join(self.CLASS_INCLUDES)}",
                field='include', value=include)
        self._validate_object_name(class_name, 'Class')
        if not transport and not local:
            raise SAPValidationError(
                "A transport is required to write a class include.", field='transport')
        if not source or not str(source).strip():
            raise SAPValidationError("Include source must not be empty.", field='source')

        class_url = f"/sap/bc/adt/oo/classes/{adt_name(class_name)}"
        include_url = f"{self.url}{class_url}/includes/{include}"
        lock_handle = self.lock_object(class_url, transport=transport or None,
                                       allow_no_transport=bool(local))
        created = False
        try:
            params = {'corrNr': transport} if transport else {}
            if lock_handle and lock_handle not in ('NO_LOCK_SUPPORT', 'IMPLICIT_LOCK'):
                params['lockHandle'] = lock_handle

            probe = self.session.get(include_url, headers=self._get_headers('text/plain'),
                                     timeout=self.timeout_short)
            etag = None
            if probe.status_code == 404:
                post_headers = self._get_headers('text/plain')
                post_headers.pop('Content-Type', None)
                post_headers['X-sap-adt-sessiontype'] = 'stateful'
                resp = self._request_with_csrf_retry('post', include_url, headers=post_headers,
                                                     params=params)
                if resp.status_code not in (200, 201, 204):
                    raise SAPADTError(
                        f"Could not create the {include} include of {class_name.upper()}",
                        status_code=resp.status_code, endpoint=include_url,
                        response_text=(resp.text or '')[:600])
                created = True
            elif probe.status_code == 200:
                etag = probe.headers.get('ETag') or probe.headers.get('etag')
            else:
                raise SAPADTError(
                    f"Could not read the {include} include of {class_name.upper()}",
                    status_code=probe.status_code, endpoint=include_url,
                    response_text=(probe.text or '')[:600])

            put_headers = self._get_headers('text/plain', 'text/plain')
            put_headers['X-sap-adt-sessiontype'] = 'stateful'
            if etag:
                put_headers['If-Match'] = etag
            resp = self._request_with_csrf_retry('put', include_url, headers=put_headers,
                                                 data=source.encode('utf-8'), params=params)
            if resp.status_code not in (200, 201, 204):
                raise SAPADTError(
                    f"Could not write the {include} include of {class_name.upper()}",
                    status_code=resp.status_code, endpoint=include_url,
                    response_text=(resp.text or '')[:1200])
        finally:
            self.unlock_object(class_url, lock_handle)
        return {
            'success': True,
            'include': include,
            'include_created': created,
            'name': class_name.upper(),
            'message': f"{include} include of {class_name.upper()} written (class not yet activated)",
        }

    def create_service_definition(self, name, source, description, package_name,
                                  transport=None):
        """Create a service definition (SRVD) from its source.

        Same two steps as the other source-bearing DDIC objects: POST the shell, PUT
        the source to /source/main. The media type is the one this system's ADT
        discovery declares for the collection (`application/vnd.sap.adt.ddic.srvd.v1+xml`).
        Not activated here.
        """
        self._validate_object_name(name, 'Service Definition')
        self._validate_package_name(package_name)
        self._validate_transport(transport)
        if not self.csrf_token:
            self.fetch_csrf_token()

        esc = xml_escape
        srvd_xml = f'''<?xml version="1.0" encoding="UTF-8"?>
<srvd:srvdSource xmlns:srvd="http://www.sap.com/adt/ddic/srvdsources"
                 xmlns:adtcore="http://www.sap.com/adt/core"
                 adtcore:description="{esc(description, {'"': '&quot;'})}"
                 adtcore:name="{name.upper()}"
                 adtcore:type="SRVD/SRV"
                 adtcore:masterLanguage="{self.language}"
                 srvd:srvdSourceType="S">
  <adtcore:packageRef adtcore:name="{package_name.upper()}"/>
</srvd:srvdSource>'''
        ct = 'application/vnd.sap.adt.ddic.srvd.v1+xml'
        params = {}
        if transport:
            params['corrNr'] = transport
        response = self._request_with_csrf_retry(
            'post', f"{self.url}/sap/bc/adt/ddic/srvd/sources",
            headers=self._get_headers(ct, ct), data=srvd_xml.encode('utf-8'),
            params=params, timeout=self.timeout_default)
        if response.status_code not in (200, 201):
            raise SAPADTError("Failed to create service definition",
                              status_code=response.status_code,
                              response_text=response.text[:4000])
        object_url = f'/sap/bc/adt/ddic/srvd/sources/{adt_name(name)}'
        source_error = None
        try:
            self.set_object_source(f"{object_url}/source/main", source, lock_handle=None,
                                   transport=transport)
        except Exception as e:  # noqa: BLE001 - reported, never swallowed
            source_error = str(e)
        return {
            'success': source_error is None,
            'source_uploaded': source_error is None,
            'error': source_error or '',
            'object_url': object_url,
            'message': f'Service definition {name} created',
        }

    def create_behavior_implementation(self, name, behavior_definition,
                                       package_name, description='', transport='',
                                       source=None, activate=True):
        """Create an ABAP Behavior Implementation (BIMP)

        Args:
            name: Behavior Implementation name (e.g., 'ZBP_MY_ENTITY')
            behavior_definition: Behavior Definition name (e.g., 'ZI_MY_BDEF')
            package_name: Package name
            description: Description text
            transport: Transport request number
            source: BIMP source code (optional)
            activate: Activate after creation

        Returns:
            dict with success status
        """
        self._validate_object_name(name, 'Behavior Implementation')
        self._validate_package_name(package_name)

        if not self.csrf_token:
            self.fetch_csrf_token()

        # Build BIMP XML
        bimp_xml = f'''<?xml version="1.0" encoding="UTF-8"?>
<bimpl:behaviorImplementation xmlns:bimpl="http://www.sap.com/adt/behaviorImplementations"
                               xmlns:adtcore="http://www.sap.com/adt/core"
                               adtcore:name="{name.upper()}"
                               adtcore:description="{self._xml_escape(description or name)}"
                               adtcore:masterLanguage="{self.language}">
  <adtcore:packageRef adtcore:uri="/sap/bc/adt/packages/{adt_name(package_name)}"
                      adtcore:type="DEVC/K"
                      adtcore:name="{package_name.upper()}"/>
  <bimpl:behaviorDefinitionRef adtcore:uri="/sap/bc/adt/bo/behaviordefinitions/{adt_name(behavior_definition)}"
                                adtcore:name="{behavior_definition.upper()}"/>
</bimpl:behaviorImplementation>'''

        headers = self._get_headers(
            'application/vnd.sap.adt.behaviorImplementation+xml',
            'application/vnd.sap.adt.behaviorImplementation+xml'
        )

        params = {}
        if transport:
            params['corrNr'] = transport

        response = self.session.post(
            f"{self.url}/sap/bc/adt/behaviorimplementations",
            headers=headers,
            data=bimp_xml.encode('utf-8'),
            params=params,
            timeout=self.timeout_default
        )

        if response.status_code not in [200, 201]:
            raise SAPADTError(
                f"Failed to create behavior implementation",
                status_code=response.status_code,
                response_text=response.text[:4000]
            )

        object_url = f'/sap/bc/adt/behaviorimplementations/{adt_name(name)}'

        # Upload source if provided. A swallowed failure here returns an empty
        # object reported as created; the source IS the object, so this is fatal.
        source_error = None
        if source:
            try:
                self.set_object_source(f"{object_url}/source/main", source, lock_handle=None, transport=transport)
            except Exception as e:
                source_error = str(e)
                if self.debug_enabled:
                    self._debug(f"[DEBUG] BIMP source upload failed: {e}")

        # Activation is reported, not swallowed, but it is NOT fatal: a behaviour
        # object over dependencies that are still inactive legitimately fails to
        # activate, and the fix is to activate them, not to recreate this.
        activated, activation_error = None, None
        if activate and source_error is None:
            try:
                activated, activation_error = _activation_outcome(
                    self.activate_object(name.upper(), object_url))
            except Exception as e:
                activated = False
                activation_error = str(e)
                if self.debug_enabled:
                    self._debug(f"[DEBUG] BIMP activation failed: {e}")

        return {
            'success': source_error is None,
            'source_uploaded': source_error is None,
            'activated': activated,
            'error': source_error or '',
            'activation_error': activation_error or '',
            'object_url': object_url,
            'name': name.upper(),
            'message': f'Behavior implementation {name} created'
        }

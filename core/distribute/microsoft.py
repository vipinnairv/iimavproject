"""Sign in on Microsoft's own page and send through Microsoft Graph, so the app never sees a password.

IT registers the app once and gives two IDs, which are not secret. The pass that Microsoft gives works for about an hour
and stays in memory only.
"""
import base64
import hashlib
import json
import secrets
import time
import urllib.error
import urllib.parse
import urllib.request
from dataclasses import dataclass, field

LOGIN, GRAPH = "https://login.microsoftonline.com", "https://graph.microsoft.com/v1.0"
SCOPE = f"{GRAPH.removesuffix('/v1.0')}/Mail.Send {GRAPH.removesuffix('/v1.0')}/User.Read"
MOST = 4_000_000  # Graph takes about 4 MB in one request
WAIT = 600  # seconds to finish the sign in


class MicrosoftError(ValueError):
    """Shown to the user as it is. `unsure` when the email may have gone."""

    def __init__(self, say: str, unsure: bool = False):
        super().__init__(say)
        self.unsure = unsure


@dataclass
class Account:
    names: set[str]  # addresses this person can send as
    mail: str
    till: float
    token: str = field(repr=False)

    @property
    def live(self) -> bool:
        return self.till > time.time()


def _call(url: str, data: bytes | None = None, **headers) -> bytes:
    request = urllib.request.Request(url, data=data, headers={k.replace("_", "-"): v for k, v in headers.items()})
    try:
        with urllib.request.urlopen(request, timeout=60) as r:
            return r.read()
    except urllib.error.HTTPError as e:
        try:
            x = json.loads(e.read())
            why = x.get("error_description") or x["error"]["message"]
        except (ValueError, KeyError, TypeError, AttributeError):
            why = f"error {e.code}"
        if e.code == 401:
            why = "The Microsoft sign in is over. Please sign in again"
        elif e.code == 429:
            why = "Microsoft asks to wait. Please try again after some minutes"
        raise MicrosoftError(str(why).splitlines()[0][:250], unsure=e.code >= 500) from None
    except OSError as e:
        raise MicrosoftError(f"Microsoft could not be reached: {str(e)[:150]}", unsure=True) from None


class SignIns:
    """Who has signed in to Microsoft, by name in this app."""

    def __init__(self):
        self.waiting: dict[str, tuple] = {}
        self.accounts: dict[str, Account] = {}

    def start(self, who: str, tenant: str, client: str, back: str) -> str:
        now = time.time()
        self.waiting = {k: v for k, v in self.waiting.items() if v[0] > now and v[1] != who}
        state, check = secrets.token_urlsafe(32), secrets.token_urlsafe(64)
        self.waiting[state] = (now + WAIT, who, tenant, client, back, check)
        challenge = base64.urlsafe_b64encode(hashlib.sha256(check.encode()).digest()).rstrip(b"=").decode()
        return f"{LOGIN}/{tenant}/oauth2/v2.0/authorize?" + urllib.parse.urlencode(dict(
            client_id=client, response_type="code", redirect_uri=back, response_mode="query", scope=SCOPE, state=state,
            code_challenge=challenge, code_challenge_method="S256", prompt="select_account"))

    def finish(self, state: str, code: str, error: str = "") -> tuple[str, Account]:
        """`state` works once and ties the answer to the person who began."""
        till, who, tenant, client, back, check = self.waiting.pop(state, (0,) * 6)
        if till < time.time():
            raise MicrosoftError("This sign in is too old. Please start again from the app")
        if error or not code:
            raise MicrosoftError(f"Microsoft did not allow the sign in: {(error or 'no reason given').splitlines()[0][:250]}")
        form = dict(client_id=client, grant_type="authorization_code", code=code, redirect_uri=back, code_verifier=check, scope=SCOPE)
        got = json.loads(_call(f"{LOGIN}/{tenant}/oauth2/v2.0/token", urllib.parse.urlencode(form).encode()))
        me = json.loads(_call(f"{GRAPH}/me?$select=mail,userPrincipalName", Authorization=f"Bearer {got['access_token']}"))
        names = {x.lower() for x in (me.get("mail"), me.get("userPrincipalName")) if x}
        account = Account(names, me.get("mail") or me["userPrincipalName"], time.time() + int(got["expires_in"]) - 60, got["access_token"])
        self.accounts[who] = account
        return who, account

    def of(self, who: str) -> Account | None:
        a = self.accounts.get(who)
        return a if a and a.live else None

    def forget(self, who: str) -> None:
        self.accounts.pop(who, None)


def post(account: Account, mime: bytes) -> None:
    _call(f"{GRAPH}/me/sendMail", base64.b64encode(mime), Authorization=f"Bearer {account.token}", Content_Type="text/plain")

"""The dashboard's Social page (/api/social...): accounts, channel ticks, the switch and the calendar. Keys go in and never come back."""
import socialaccounts
import socialown
import socialqueue
import tenantmode


def view() -> dict:
    if tenantmode.is_tenant():
        raise ValueError("not available in a user studio")
    return {**socialaccounts.view(), "calendar": socialqueue.calendar(), "next": socialqueue.next_up(), "waiting": socialqueue.waiting(), "troubles": socialqueue.troubles()}


def handle(path: str, body: dict) -> dict:
    if tenantmode.is_tenant():
        raise ValueError("not available in a user studio")
    what = path.removeprefix("/api/social/")
    if what == "account/add":
        socialaccounts.add(str(body.get("name", "")), str(body.get("key", "")))
    elif what == "account/remove":
        socialaccounts.remove(str(body.get("id", "")))
    elif what == "account/refresh":
        socialaccounts.refresh(str(body.get("id", "")))
    elif what == "channel":
        socialaccounts.set_channel(str(body.get("account", "")), str(body.get("channel", "")), body.get("on") is True, str(body.get("time", "")))
    elif what == "skip":
        socialaccounts.set_skip(str(body.get("slug", "")), str(body.get("channel", "")), body.get("skip") is True)
    elif what == "own/add":
        channels = body.get("channels") if isinstance(body.get("channels"), list) else []
        try:
            socialown.add(str(body.get("media", "")), body.get("caption", ""), str(body.get("when", "")), [str(c) for c in channels], body.get("ai") is True)
        except ValueError:
            socialown.path(str(body.get("media", ""))).unlink(missing_ok=True)  # the page uploads again on the next press
            raise
    elif what == "own/cancel":
        there = socialown.cancel(str(body.get("id", "")))
        if there:
            return {"ok": True, "note": f"Already in Buffer for {', '.join(there)}: delete it there."}
    elif what == "enabled":
        socialaccounts.set_enabled(body.get("on") is True)
    else:
        raise ValueError("unknown action")
    return {"ok": True}

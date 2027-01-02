"""The only code that talks to Buffer (developers.buffer.com, read 25 Dec 2026): GraphQL at api.buffer.com, file upload (tus, one request) at uploads.buffer.com.
The key goes only to those two addresses: redirects are refused, and no error message carries it. Plan: docs/superpowers/specs/2026-12-25-social-manager-design.md."""
import base64
import json
import urllib.error
import urllib.request
from pathlib import Path

API = "https://api.buffer.com"
UPLOAD = "https://uploads.buffer.com/uploads"
MAX_UPLOAD = 100 * 1024 * 1024  # one request carries at most this much; a Short is far smaller


class TransportError(Exception):
    """No answer arrived."""


class Refused(Exception):
    """Buffer said no: nothing was made."""


class Trouble(Exception):
    """The key, a limit or the connection: nothing was made and the video is not at fault."""


class Unknown(Exception):
    """The request left and we cannot tell whether a post was made. Never send it again without looking."""


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self, *a, **k):
        return None


def _urllib(method, url, headers, data, timeout):
    req = urllib.request.Request(url, data=data, headers={**headers, "User-Agent": "studio"}, method=method)
    try:
        with urllib.request.build_opener(NoRedirect).open(req, timeout=timeout) as r:
            return r.status, r.read()
    except urllib.error.HTTPError as e:
        return e.code, e.read()
    except (OSError, urllib.error.URLError) as e:
        raise TransportError(type(e).__name__) from None


class Client:
    def __init__(self, key: str, transport=None):
        self._key, self._send = key, transport or _urllib

    def _gql(self, query: str, variables: dict | None = None) -> dict:
        headers = {"Authorization": f"Bearer {self._key}", "Content-Type": "application/json"}
        status, raw = self._send("POST", API, headers, json.dumps({"query": query, "variables": variables or {}}).encode(), 60)
        if status in (401, 403):
            raise Trouble("Buffer rejected the key (check the key and its permissions)")
        if status == 429:
            raise Trouble("Buffer's request limit is reached; it resets by itself")
        if status != 200:
            raise TransportError(f"HTTP {status}")
        try:
            body = json.loads(raw)
        except ValueError:
            raise TransportError("unreadable answer") from None
        if body.get("errors") or not body.get("data"):
            message = "; ".join(str(e.get("message", "")) for e in body.get("errors") or [])[:300]
            raise TransportError(message.replace(self._key, "***") or "no data")
        return body["data"]

    def organizations(self) -> list[str]:
        return [o["id"] for o in self._gql("query { account { organizations { id } } }")["account"]["organizations"]]

    def channels(self, org_id: str) -> list[dict]:
        q = "query Channels($input: ChannelsInput!) { channels(input: $input) { id name displayName service } }"
        return self._gql(q, {"input": {"organizationId": org_id}})["channels"]

    def upload(self, org_id: str, path: Path) -> str:
        data = Path(path).read_bytes()
        if len(data) > MAX_UPLOAD:
            raise Refused("the video is larger than 100 MB")
        meta = ",".join(f"{k} {base64.b64encode(v.encode()).decode()}" for k, v in (("filename", Path(path).name), ("organizationId", org_id)))
        headers = {"Authorization": f"Bearer {self._key}", "Tus-Resumable": "1.0.0", "Content-Type": "application/offset+octet-stream",
                   "Upload-Length": str(len(data)), "Upload-Metadata": meta}
        status, raw = self._send("POST", UPLOAD, headers, data, 600)
        if status != 201:
            kind = Refused if status in (400, 413, 415, 422) else Trouble  # only these say something about the file itself
            raise kind(f"the upload was not accepted (HTTP {status}; the key needs the assets:write permission)")
        asset = json.loads(raw)
        if asset.get("status") != "ready":
            raise Refused(f"Buffer could not read the video ({asset.get('status')})")
        return asset["id"]

    def create_post(self, post: dict) -> dict:
        q = ("mutation Create($input: CreatePostInput!) { createPost(input: $input) { __typename "
             "... on PostActionSuccess { post { id status dueAt } } ... on MutationError { message } } }")
        try:
            out = self._gql(q, {"input": post})["createPost"] or {}
        except TransportError as e:
            raise Unknown(str(e)) from None
        if out.get("post"):
            return out["post"]
        why = str(out.get("message") or "no reason given").replace(self._key, "***")[:300]
        if out.get("__typename") in ("InvalidInputError", "NotFoundError"):
            raise Refused(why)
        if out.get("__typename") in ("LimitReachedError", "UnauthorizedError"):
            raise Trouble(why)
        raise Unknown(why)  # UnexpectedError, RestProxyError or anything new: a post may exist

    def posts(self, org_id: str, channel_id: str) -> list[dict]:
        q = "query Posts($input: PostsInput!) { posts(first: 50, input: $input) { edges { node { id text status dueAt channelId } } } }"
        out = self._gql(q, {"input": {"organizationId": org_id, "filter": {"channelIds": [channel_id]}}})
        return [e["node"] for e in out["posts"]["edges"]]

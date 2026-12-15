import unittest

from fastapi import HTTPException
from starlette.requests import Request

from vvoice.studio import _limited_body, proxy


class StudioStreamTest(unittest.IsolatedAsyncioTestCase):
    async def test_limit_including_unannounced_data(self):
        part = bytes(1 << 20)
        count = 0

        async def receive():
            nonlocal count
            count += 1
            return {"type": "http.request", "body": part if count <= 500 else b"x", "more_body": count <= 500}

        stream = _limited_body(Request({"type": "http"}, receive), 500 << 20)
        for i in range(500):
            self.assertEqual(len(await anext(stream)), len(part))
            self.assertEqual(count, i + 1)
        with self.assertRaises(HTTPException) as exc:
            await anext(stream)
        self.assertEqual(exc.exception.status_code, 413)

    async def test_reject_before_read(self):
        for path, limit in [("studio-api/call", 28), ("studio-api/transcript-media", 500)]:
            headers = [(b"content-length", str((limit << 20) + 1).encode())]
            request = Request({"type": "http", "method": "POST", "headers": headers})
            with self.assertRaises(HTTPException) as exc:
                await proxy(request, path)
            self.assertEqual(exc.exception.status_code, 413)

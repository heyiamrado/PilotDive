import json
import threading
import unittest
from http.server import BaseHTTPRequestHandler, HTTPServer

from pilot import providers
from pilot.tools import Result

ASKED = []


class Server(BaseHTTPRequestHandler):
    def do_POST(self):
        ASKED.append(json.loads(self.rfile.read(int(self.headers["Content-Length"]))))
        call = {"id": "c1", "type": "function", "function": {"name": "command", "arguments": json.dumps({"command": "start calc", "left": []})}}
        said = {"role": "assistant", "content": None, "tool_calls": [call]} if len(ASKED) == 1 else {"role": "assistant", "content": "All done"}
        body = json.dumps({"id": "1", "object": "chat.completion", "created": 1, "model": "test", "choices": [{"index": 0, "message": said, "finish_reason": "stop"}]}).encode()
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *args):
        pass


class OpenProvider(unittest.TestCase):
    def test_tool_round_trip(self):
        server = HTTPServer(("127.0.0.1", 0), Server)
        threading.Thread(target=server.serve_forever, daemon=True).start()
        ai = providers.make("open", "test", url=f"http://127.0.0.1:{server.server_port}/v1")
        ai.start("Open Calculator")
        call = ai.step().calls[0]
        self.assertEqual((call.name, call.args["command"]), ("command", "start calc"))
        ai.reply([Result(call.id, "exit code 0", "aGk=")], "The user says: thanks")
        self.assertEqual(ai.step().text, "All done")
        sent = ASKED[1]["messages"]
        self.assertEqual([m["role"] for m in sent], ["system", "user", "assistant", "tool", "user"])
        self.assertEqual(sent[3]["tool_call_id"], "c1")
        self.assertEqual([c["type"] for c in sent[4]["content"]], ["image_url", "text"])
        ai.client.close()
        server.shutdown()
        server.server_close()

    def test_needs_an_address(self):
        with self.assertRaises(ValueError):
            providers.make("open", "test", url="")


if __name__ == "__main__":
    unittest.main()

"""A mail server on this computer that only keeps what it gets, so no test sends a real email."""
import socketserver
import threading
from email import message_from_bytes, policy


class Server(socketserver.ThreadingTCPServer):
    allow_reuse_address = True
    daemon_threads = True

    def __init__(self):
        self.mails, self.refuse, self.drop, self.logins = [], set(), False, []
        super().__init__(("127.0.0.1", 0), Handler)
        threading.Thread(target=self.serve_forever, daemon=True).start()

    @property
    def port(self):
        return self.server_address[1]


class Handler(socketserver.StreamRequestHandler):
    def say(self, text):
        self.wfile.write(f"{text}\r\n".encode())

    def handle(self):
        s, to = self.server, []
        self.say("220 test")
        while line := self.rfile.readline():
            word = line.decode().strip()
            up = word.upper()
            if up.startswith("EHLO"):
                self.say("250-test\r\n250 AUTH PLAIN")
            elif up.startswith("AUTH"):
                s.logins.append(word)
                self.say("235 ok")
            elif up.startswith("RCPT"):
                who = word.split("<")[1].split(">")[0]
                if who in s.refuse:
                    self.say("550 no such user")
                else:
                    to.append(who)
                    self.say("250 ok")
            elif up == "DATA":
                self.say("354 go")
                data = b""
                while (row := self.rfile.readline()) not in (b".\r\n", b""):
                    data += row
                s.mails.append((to, message_from_bytes(data, policy=policy.default)))
                to = []
                if s.drop:  # taken, and the line goes dead before the answer
                    return
                self.say("250 ok")
            elif up == "QUIT":
                self.say("221 bye")
                return
            else:
                to = [] if up == "RSET" else to
                self.say("250 ok")

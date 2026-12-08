import os,socket,sys,base64,select
from urllib.parse import urlparse
p=urlparse(os.environ['https_proxy'])
s=socket.create_connection((p.hostname,p.port),timeout=15)
auth=base64.b64encode(f"{p.username}:{p.password}".encode()).decode()
s.sendall(f"CONNECT {sys.argv[1]}:{sys.argv[2]} HTTP/1.1\r\nHost: {sys.argv[1]}:{sys.argv[2]}\r\nProxy-Authorization: Basic {auth}\r\n\r\n".encode())
buf=b""
while b"\r\n\r\n" not in buf: buf+=s.recv(4096)
if b" 200" not in buf.split(b"\r\n")[0]: sys.exit(1)
while True:
    r,_,_=select.select([s,sys.stdin.buffer],[],[])
    if s in r:
        d=s.recv(65536)
        if not d: break
        sys.stdout.buffer.write(d); sys.stdout.buffer.flush()
    if sys.stdin.buffer in r:
        d=os.read(0,65536)
        if not d: break
        s.sendall(d)

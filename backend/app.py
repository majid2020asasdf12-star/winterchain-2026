"""WinterChain local integration sandbox. No real payments or chain writes."""
import base64, hashlib, hmac, json, os, secrets, sqlite3, time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import urlparse

DB = os.environ.get('WINTER_DB', os.path.join(os.path.dirname(__file__), 'winter.db'))
SECRET = os.environ.get('WINTER_SECRET', '')
ADMIN = os.environ.get('WINTER_ADMIN_KEY', '')
PRICE = 4900  # SAR halalas; illustrative price, change before deployment
CAPACITY = 1000
QR_TTL = 45

def b64(raw): return base64.urlsafe_b64encode(raw).rstrip(b'=').decode()
def unb64(s): return base64.urlsafe_b64decode(s + '=' * (-len(s) % 4))
def sign(data): return b64(hmac.new(SECRET.encode(), data.encode(), hashlib.sha256).digest())
def token(payload):
    body = b64(json.dumps(payload, separators=(',', ':'), sort_keys=True).encode())
    return body + '.' + sign(body)
def verify(value):
    try:
        body, mac = value.split('.')
        if not hmac.compare_digest(mac, sign(body)): return None
        data = json.loads(unb64(body))
        if data.get('exp', 0) < time.time(): return None
        return data
    except (ValueError, TypeError, UnicodeError, json.JSONDecodeError): return None

def conn():
    c = sqlite3.connect(DB, timeout=10, isolation_level=None)
    c.row_factory = sqlite3.Row
    c.execute('PRAGMA busy_timeout=10000')
    c.execute('PRAGMA journal_mode=WAL')
    c.execute('PRAGMA foreign_keys=ON')
    return c

def init():
    with conn() as c:
        c.executescript('''
        CREATE TABLE IF NOT EXISTS orders(id TEXT PRIMARY KEY, visitor_secret_hash TEXT NOT NULL, status TEXT NOT NULL, price INTEGER NOT NULL, created_at INTEGER NOT NULL);
        CREATE TABLE IF NOT EXISTS tickets(id INTEGER PRIMARY KEY AUTOINCREMENT, order_id TEXT UNIQUE NOT NULL REFERENCES orders(id), checked_in INTEGER NOT NULL DEFAULT 0, points INTEGER NOT NULL DEFAULT 0, chain_status TEXT NOT NULL DEFAULT 'pending', chain_tx TEXT);
        CREATE TABLE IF NOT EXISTS payment_events(event_id TEXT PRIMARY KEY, order_id TEXT NOT NULL);
        CREATE TABLE IF NOT EXISTS qr_nonces(nonce TEXT PRIMARY KEY, ticket_id INTEGER NOT NULL, expires_at INTEGER NOT NULL, used INTEGER NOT NULL DEFAULT 0);
        CREATE TABLE IF NOT EXISTS reward_events(event_id TEXT PRIMARY KEY, ticket_id INTEGER NOT NULL, delta INTEGER NOT NULL, created_at INTEGER NOT NULL);
        ''')

def create_order():
    oid = secrets.token_hex(12)
    visitor_secret = secrets.token_urlsafe(32)
    with conn() as c:
        c.execute('INSERT INTO orders VALUES (?,?,?,?,?)', (oid, hashlib.sha256(visitor_secret.encode()).hexdigest(), 'pending', PRICE, int(time.time())))
    return {'order_id': oid, 'visitor_secret': visitor_secret, 'amount_halalas': PRICE, 'currency': 'SAR', 'status': 'pending', 'checkout': 'demo-only'}

def paid(order_id, event_id):
    """Only call after independently verifying a PSP's signature and amount/currency/order mapping."""
    c = conn()
    try:
        c.execute('BEGIN IMMEDIATE')
        order = c.execute('SELECT * FROM orders WHERE id=?', (order_id,)).fetchone()
        if not order: raise ValueError('Order not found')
        if c.execute('SELECT 1 FROM payment_events WHERE event_id=?', (event_id,)).fetchone():
            c.execute('COMMIT'); return {'status':'duplicate_event'}
        c.execute('INSERT INTO payment_events VALUES (?,?)', (event_id, order_id))
        if order['status'] == 'pending':
            count = c.execute('SELECT COUNT(*) AS n FROM tickets').fetchone()['n']
            if count >= CAPACITY: raise ValueError('Sold out; payment requires refund')
            c.execute("UPDATE orders SET status='paid' WHERE id=?", (order_id,))
            c.execute('INSERT INTO tickets(order_id) VALUES (?)', (order_id,))
        c.execute('COMMIT')
        return {'status':'paid'}
    except Exception:
        c.execute('ROLLBACK'); raise
    finally: c.close()

def ticket_for(order_id, visitor_secret):
    with conn() as c:
        order = c.execute('SELECT * FROM orders WHERE id=?', (order_id,)).fetchone()
        if not order or not hmac.compare_digest(order['visitor_secret_hash'], hashlib.sha256(visitor_secret.encode()).hexdigest()): raise PermissionError('Invalid ticket credentials')
        t = c.execute('SELECT * FROM tickets WHERE order_id=?', (order_id,)).fetchone()
        return dict(t) if t else {'order_id':order_id, 'status':order['status']}

def issue_qr(order_id, visitor_secret):
    t = ticket_for(order_id, visitor_secret)
    if 'id' not in t or t['checked_in']: raise ValueError('Ticket not active or already checked in')
    nonce = secrets.token_urlsafe(18)
    exp = int(time.time()) + QR_TTL
    with conn() as c: c.execute('INSERT INTO qr_nonces VALUES (?,?,?,0)', (nonce,t['id'],exp))
    return {'qr_token':token({'ticket_id':t['id'],'nonce':nonce,'exp':exp,'scope':'checkin'}),'expires_in_seconds':QR_TTL}

def checkin(qr):
    payload = verify(qr)
    if not payload or payload.get('scope') != 'checkin': raise PermissionError('Invalid or expired QR')
    c = conn()
    try:
        c.execute('BEGIN IMMEDIATE')
        cur = c.execute('UPDATE qr_nonces SET used=1 WHERE nonce=? AND ticket_id=? AND used=0 AND expires_at>=?', (payload['nonce'],payload['ticket_id'],int(time.time())))
        if cur.rowcount != 1: raise ValueError('QR already used or expired')
        cur = c.execute('UPDATE tickets SET checked_in=1 WHERE id=? AND checked_in=0', (payload['ticket_id'],))
        if cur.rowcount != 1: raise ValueError('Ticket already checked in')
        c.execute('COMMIT')
        return {'ticket_id':payload['ticket_id'],'checked_in':True,'chain_status':'pending'}
    except Exception:
        c.execute('ROLLBACK'); raise
    finally: c.close()

def reward(ticket_id, delta, event_id):
    if not isinstance(delta,int) or isinstance(delta,bool) or delta == 0 or abs(delta)>1000: raise ValueError('Invalid points delta')
    c=conn()
    try:
        c.execute('BEGIN IMMEDIATE')
        if c.execute('SELECT 1 FROM reward_events WHERE event_id=?',(event_id,)).fetchone():
            c.execute('COMMIT'); return {'status':'duplicate_event'}
        t=c.execute('SELECT points,checked_in FROM tickets WHERE id=?',(ticket_id,)).fetchone()
        if not t or not t['checked_in']: raise ValueError('Ticket not checked in')
        if t['points']+delta<0: raise ValueError('Insufficient points')
        c.execute('UPDATE tickets SET points=points+? WHERE id=?',(delta,ticket_id))
        c.execute('INSERT INTO reward_events VALUES (?,?,?,?)',(event_id,ticket_id,delta,int(time.time())))
        c.execute('COMMIT'); return {'points':t['points']+delta}
    except Exception:
        c.execute('ROLLBACK'); raise
    finally:c.close()

class Handler(BaseHTTPRequestHandler):
    def reply(self,code,obj):
        data=json.dumps(obj,ensure_ascii=False).encode()
        self.send_response(code); self.send_header('Content-Type','application/json; charset=utf-8'); self.send_header('Content-Length',str(len(data))); self.send_header('Cache-Control','no-store'); self.send_header('Access-Control-Allow-Origin','http://127.0.0.1:8081'); self.end_headers(); self.wfile.write(data)
    def post(self):
        try:
            size=int(self.headers.get('Content-Length','0'))
            if size>8192 or size<0: return self.reply(413,{'error':'Body too large'})
            data=json.loads(self.rfile.read(size) or b'{}')
            if not isinstance(data,dict): raise ValueError('JSON object required')
            path=urlparse(self.path).path
            if path=='/api/orders': return self.reply(201,create_order())
            if path=='/api/ticket': return self.reply(200,ticket_for(data['order_id'],data['visitor_secret']))
            if path=='/api/qr': return self.reply(200,issue_qr(data['order_id'],data['visitor_secret']))
            if path.startswith('/api/admin/'):
                if not hmac.compare_digest(self.headers.get('X-Admin-Key',''),ADMIN): raise PermissionError('Admin key required')
                if path=='/api/admin/demo-pay':
                    if os.environ.get('WINTER_DEMO_MODE')!='1': raise PermissionError('Demo payment disabled')
                    return self.reply(200,paid(data['order_id'],data['event_id']))
                if path=='/api/admin/checkin': return self.reply(200,checkin(data['qr_token']))
                if path=='/api/admin/reward': return self.reply(200,reward(data['ticket_id'],data['delta'],data['event_id']))
            return self.reply(404,{'error':'Not found'})
        except (KeyError, ValueError, TypeError, json.JSONDecodeError) as e: self.reply(400,{'error':str(e)})
        except PermissionError as e: self.reply(403,{'error':str(e)})
        except Exception:
            self.reply(500,{'error':'Internal server error'})
    do_POST=post
    def do_OPTIONS(self):
        self.send_response(204); self.send_header('Access-Control-Allow-Origin','http://127.0.0.1:8081'); self.send_header('Access-Control-Allow-Methods','POST, GET, OPTIONS'); self.send_header('Access-Control-Allow-Headers','Content-Type, X-Admin-Key'); self.end_headers()
    def do_GET(self):
        if self.path=='/api/health': return self.reply(200,{'status':'ok','mode':'local-demo','chain':'not-connected'})
        self.reply(404,{'error':'Not found'})

if __name__=='__main__':
    if len(SECRET)<32 or len(ADMIN)<24 or SECRET==ADMIN: raise SystemExit('Set distinct WINTER_SECRET (>=32 chars) and WINTER_ADMIN_KEY (>=24 chars)')
    init()
    host=os.environ.get('WINTER_HOST','127.0.0.1')
    port=int(os.environ.get('WINTER_PORT','8080'))
    print(f'WinterChain local API: http://{host}:{port} (demo mode: {os.environ.get("WINTER_DEMO_MODE")=="1"})')
    ThreadingHTTPServer((host,port),Handler).serve_forever()

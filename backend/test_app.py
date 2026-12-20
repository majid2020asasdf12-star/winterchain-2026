import os, tempfile, unittest, importlib
class WinterTests(unittest.TestCase):
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory()
        os.environ['WINTER_DB']=self.temp.name+'/test.db'
        os.environ['WINTER_SECRET']='test-secret-of-more-than-32-characters-123'
        os.environ['WINTER_ADMIN_KEY']='test-admin-key-of-adequate-length'
        import app
        self.a=importlib.reload(app); self.a.init()
    def tearDown(self): self.temp.cleanup()
    def ready(self):
        a=self.a; o=a.create_order(); a.paid(o['order_id'],'payment-'+o['order_id']); return o
    def test_order_payment_idempotent(self):
        a=self.a; o=self.ready()
        self.assertEqual(a.paid(o['order_id'],'payment-'+o['order_id'])['status'],'duplicate_event')
        self.assertEqual(a.ticket_for(o['order_id'],o['visitor_secret'])['id'],1)
    def test_bad_secret(self):
        o=self.ready()
        with self.assertRaises(PermissionError): self.a.ticket_for(o['order_id'],'wrong')
    def test_qr_replay_and_rewards(self):
        a=self.a; o=self.ready(); q=a.issue_qr(o['order_id'],o['visitor_secret'])['qr_token']
        self.assertTrue(a.checkin(q)['checked_in'])
        with self.assertRaises(ValueError): a.checkin(q)
        self.assertEqual(a.reward(1,50,'visit-1')['points'],50)
        self.assertEqual(a.reward(1,50,'visit-1')['status'],'duplicate_event')
        self.assertEqual(a.reward(1,-20,'redeem-1')['points'],30)
        with self.assertRaises(ValueError): a.reward(1,-40,'redeem-2')
    def test_tampered_qr(self):
        a=self.a; o=self.ready(); q=a.issue_qr(o['order_id'],o['visitor_secret'])['qr_token']
        with self.assertRaises(PermissionError): a.checkin(q+'bad')
    def test_capacity(self):
        a=self.a; old=a.CAPACITY; a.CAPACITY=1
        try:
            self.ready(); o=a.create_order()
            with self.assertRaises(ValueError): a.paid(o['order_id'],'second')
        finally: a.CAPACITY=old
    def test_unpaid_no_qr(self):
        a=self.a; o=a.create_order()
        with self.assertRaises(ValueError): a.issue_qr(o['order_id'],o['visitor_secret'])
    def test_rewards_before_entry(self):
        self.ready()
        with self.assertRaises(ValueError): self.a.reward(1,20,'pre-entry')
if __name__=='__main__': unittest.main()

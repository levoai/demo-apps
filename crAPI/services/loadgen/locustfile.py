import base64
import json
import time
import os
import random
import string
import uuid
from locust import HttpUser, task, between

MERCHANT_IDS = ["merch_7f2a91", "merch_4b8c12", "merch_0d3e55", "merch_load01"]

# The URL the *workshop service* is asked to call back, so it is resolved from inside the
# deployment, not from wherever locust runs. The old value (http://localhost:8888/...) is
# the docker-compose port mapping seen from the host: inside the workshop container nothing
# listens on 8888, so every call returned
#   400 {"message":"Could not connect to mechanic api."}
# `crapi-web` is the service name in both the k8s manifests and docker-compose, and it
# fronts /workshop, so this resolves in either. Overridable for other deployments.
MECHANIC_API = os.environ.get(
    "MECHANIC_API", "http://crapi-web/workshop/api/mechanic/receive_report"
)

class QuickstartUser(HttpUser):
    letters = string.ascii_lowercase
    funds = 1
    password = ""
    name = ""
    email = ""
    number = ""
    token = 0
    post_id = ""
    host = "http://localhost:8888"
    wait_time = between(1, 5)
    merchant_id = ""
    # class-level: accumulates IDs across all user instances for BOLA testing
    all_transaction_ids = []

    def set_name(self):
        self.name = ''.join(random.choice(self.letters) for i in range(8))
    
    def set_password(self):
        self.password = self.name + "A1!"
    
    def set_number(self):
        for i in range(10):
            self.number += str(random.randint(0, 9))

    def set_email(self):
        self.email = self.name + "@example.com"

    '''
    Main action for each user. Stresses endpoints that 
    an average user might exercise.
    '''
    @task
    def start_user_action(self):
        #homepage
        with self.client.get("/", catch_response = True) as response:
            if response.status_code >= 400:
                print(f"Couldn't get homepage: response {response.status_code}")
        #dashboard
        with self.client.get("/identity/api/v2/user/dashboard", catch_response = True) as response:
            if response.status_code >= 400:
                print(f"Couldn't get dashboard: response {response.status_code}")
        #get vehicle
        with self.client.get("/identity/api/v2/vehicle/vehicles", catch_response = True) as response:
            if response.status_code >= 400:
                print(f"Couldn't get vehicle: response {response.status_code}")
        #mirror endpoint
        original_payload = {
            "request_id": f"mirror-{int(time.time() * 1000)}",
            "metadata": {
                "source": "locust-loadgen",
                "scenario": "default-user-journey",
            },
            "data": {
                "message": "Mirror endpoint payload",
                "timestamp": int(time.time()),
            },
        }
        encoded_payload = base64.b64encode(json.dumps(original_payload).encode("utf-8")).decode("utf-8")
        payload = {"payload": encoded_payload}
        with self.client.post("/identity/api/mirror", json=payload, catch_response = True) as response:
            if response.status_code >= 400:
                print(f"Mirror endpoint failed: response {response.status_code}")
            else:
                try:
                    echoed = response.json()
                    if echoed != payload:
                        print(f"Unexpected mirror response: {response.text}")
                    else:
                        decoded = json.loads(base64.b64decode(echoed["payload"]).decode("utf-8"))
                        if decoded != original_payload:
                            print(f"Decoded mirror payload mismatch: {decoded}")
                except ValueError:
                    print(f"Mirror endpoint returned non-JSON: {response.text}")
        #get mechanics
        with self.client.get("/workshop/api/mechanic", catch_response = True) as response:
            if response.status_code >= 400:
                print(f"Couldn't get all mechanics: response {response.status_code}")
        #post mechanic request
        with self.client.post("/workshop/api/merchant/contact_mechanic", json={"mechanic_api": MECHANIC_API,
            "mechanic_code": "TRAC_MECH1",
            "number_of_repeats": 0,
            "repeat_request_if_failed": False,
            "problem_details": "My car has engine trouble, and I need urgent help!",
            "vin": "0BZCX25UTBJ987271"}, catch_response = True) as response:
            if response.status_code >= 400:
                print(f"Couldn't contact mechanic: response {response.status_code}")
        #get mechanic reports
        with self.client.get("/workshop/api/mechanic/user_reports", catch_response = True) as response:
            if response.status_code >= 400:
                print(f"Couldn't get all service reports: response {response.status_code}")
        #get products
        self.client.get("/workshop/api/shop/products", catch_response = True)
        if self.funds:
            #create order (if enough funds)
            with self.client.post("/workshop/api/shop/orders", json={"product_id": random.randint(1, 2), "quantity": 1}, catch_response = True) as response:
                if response.status_code > 400:
                    print(f"Couldn't create order: response {response.status_code}")
                elif response.status_code == 400:
                    self.funds = -1
                    print("Insufficient funds")
                else:
                    self.token = response.json()["id"]
        #validate coupon
        with self.client.post("/community/api/v2/coupon/validate-coupon", json={"coupon_code": "TRAC075"}, catch_response = True) as response:
            if response.status_code >= 400:
                print(f"Couldn't validate coupon: response {response.status_code}")
        #get past orders
        with self.client.get("/workshop/api/shop/orders/all", catch_response = True) as response:
            if response.status_code >= 400:
                print(f"Couldn't get all orders: response {response.status_code}")
        if self.funds:
            #return order (if one exists)
            with self.client.post(f"/workshop/api/shop/orders/return_order?token={self.token}", catch_response = True) as response:
                if response.status_code >= 400:
                    print(f"Couldn't return order: response {response.status_code}")
            if self.funds == -1:
                self.funds = 0

        #get posts on community
        with self.client.get(f"/community/api/v2/community/posts/recent", catch_response = True) as response:
            if response.status_code >= 400:
                print(f"Couldn't get posts: response {response.status_code}")
        #return order
        with self.client.post("/community/api/v2/community/posts",
        json={"content":"I especially love the community feature. It makes getting all my passwords stolen more engaging!",
         "title":"This API is great!"}, catch_response = True) as response:
            if response.status_code >= 400:
                print(f"Couldn't create post: response {response.status_code}")
            else:
                self.post_id = response.json()["id"]
        #comment on post (if it exists)
        if self.post_id != "":
            with self.client.post(f"/community/api/v2/community/posts/{self.post_id}/comment",
            json={"content":"I know, right? I love identity fraud!"}, catch_response = True) as response:
                if response.status_code >= 400:
                    print(f"Couldn't create post: response {response.status_code}")
        #get specific post
        if self.post_id != "":
            with self.client.get(f"/community/api/v2/community/posts/{self.post_id}",
             catch_response = True) as response:
                if response.status_code >= 400:
                    print(f"Couldn't get post {self.post_id}: response {response.status_code}")
        #getting QR code to return
        with self.client.get(f"/workshop/api/shop/return_qr_code", json={"accept":"*/*"}, catch_response = True) as response:
            if response.status_code >= 400:
                print(f"Couldn't get QR code: response {response.status_code}")
                
    def _payment_headers(self):
        return {
            "X-Levo-Merchant-ID":          self.merchant_id,
            "X-Levo-Terminal-ID":          "TERM-LOCUST-01",
            "X-Levo-Request-Timestamp":    time.strftime('%Y-%m-%dT%H:%M:%S.000Z', time.gmtime()),
            "X-Levo-Idempotency-Key":      str(uuid.uuid4()),
            "X-RequestID":                 str(uuid.uuid4()),
        }

    @task
    def payments_auth_capture_refund(self):
        """AUTH → CAPTURE → REFUND happy path"""
        amount = random.randint(100, 5000)
        headers = self._payment_headers()

        # AUTH
        with self.client.post("/payments/api/payments/auth", json={
            "transaction": {
                "amount": {"value": amount, "currency": "USD"},
                "order": {"line_items": [{"merchant_category_code": "5411"}]},
            },
            "card": {
                "card_number": "4111111111111111",
                "bin": "411111",
                "expiry": "12/27",
                "holder_name": self.name,
                "last4": "1111",
            },
        }, headers=headers, catch_response=True) as r:
            if r.status_code >= 400:
                r.failure(f"AUTH failed: {r.status_code}")
                return
            auth_txn_id = r.json().get("transaction", {}).get("transaction_id")
            if not auth_txn_id:
                r.failure("AUTH response missing transaction_id")
                return
            QuickstartUser.all_transaction_ids.append(auth_txn_id)

        # CAPTURE
        with self.client.post("/payments/api/payments/capture", json={
            "original_transaction_id": auth_txn_id,
            "capture": {"amount": {"value": amount, "currency": "USD"}},
        }, headers=self._payment_headers(), catch_response=True) as r:
            if r.status_code >= 400:
                r.failure(f"CAPTURE failed: {r.status_code}")
                return
            cap_txn_id = r.json()["transaction"]["transaction_id"]

        # REFUND
        with self.client.post("/payments/api/payments/refund", json={
            "original_transaction_id": cap_txn_id,
            "refund": {"amount": {"value": amount, "currency": "USD"}},
        }, headers=self._payment_headers(), catch_response=True) as r:
            if r.status_code >= 400:
                r.failure(f"REFUND failed: {r.status_code}")

    @task
    def payments_auth_reversal(self):
        """AUTH → REVERSAL"""
        amount = random.randint(100, 3000)
        with self.client.post("/payments/api/payments/auth", json={
            "transaction": {"amount": {"value": amount, "currency": "USD"}},
        }, headers=self._payment_headers(), catch_response=True) as r:
            if r.status_code >= 400:
                r.failure(f"AUTH failed: {r.status_code}")
                return
            auth_id = r.json()["transaction"]["auth_id"]

        with self.client.post(f"/payments/api/payments/reversal/{auth_id}", json={
            "reversal": {"reason": {"code": "CUSTOMER_REQUEST"}},
        }, headers=self._payment_headers(), catch_response=True) as r:
            if r.status_code >= 400:
                r.failure(f"REVERSAL failed: {r.status_code}")

    @task
    def payments_sale(self):
        """Standalone SALE"""
        with self.client.post("/payments/api/payments/sale", json={
            "transaction": {"amount": {"value": random.randint(50, 2000), "currency": "USD"}},
        }, headers=self._payment_headers(), catch_response=True) as r:
            if r.status_code >= 400:
                r.failure(f"SALE failed: {r.status_code}")
            else:
                txn_id = r.json().get("transaction", {}).get("transaction_id")
                if txn_id:
                    QuickstartUser.all_transaction_ids.append(txn_id)

    @task
    def payments_credit(self):
        """Standalone CREDIT (loyalty/goodwill)"""
        with self.client.post("/payments/api/payments/credit", json={
            "credit": {
                "amount": {"value": random.randint(10, 500), "currency": "USD"},
                "funding_source": {"account_id": "LOYALTY-POOL"},
            },
        }, headers=self._payment_headers(), catch_response=True) as r:
            if r.status_code >= 400:
                r.failure(f"CREDIT failed: {r.status_code}")

    @task
    def payments_list_transactions(self):
        """List own transactions"""
        with self.client.get("/payments/api/payments/transactions",
                             headers=self._payment_headers(),
                             catch_response=True) as r:
            if r.status_code >= 400:
                r.failure(f"LIST transactions failed: {r.status_code}")

    @task
    def payments_transaction_detail_bola(self):
        """BOLA: fetch a transaction created by another user (no ownership check on server)"""
        candidates = [t for t in QuickstartUser.all_transaction_ids]
        if not candidates:
            return
        txn_id = random.choice(candidates)
        with self.client.get(f"/payments/api/payments/transactions/{txn_id}",
                             headers=self._payment_headers(),
                             catch_response=True) as r:
            if r.status_code >= 400:
                r.failure(f"GET transaction failed: {r.status_code}")

    def _dual_auth_pick(self, token, stepped_up_token):
        """Randomly send `token`, `stepped-up-token`, or both -- exercises every
        leg of the fixture's OR-auth check across load-gen runs."""
        choice = random.choice(["token", "stepped-up-token", "both"])
        return {
            "token":            token if choice in ("token", "both") else None,
            "stepped-up-token": stepped_up_token if choice in ("stepped-up-token", "both") else None,
        }

    @task
    def payments_dual_auth_fixture(self):
        """Mint a dual-token pair and exercise every header/cookie OR-auth
        scenario so the dual-token fixture shows up in traffic."""
        with self.client.get("/payments/api/dual-auth/sample-token", catch_response=True) as r:
            if r.status_code >= 400:
                r.failure(f"sample-token failed: {r.status_code}")
                return
            pair = r.json()
        token, stepped_up = pair.get("token"), pair.get("stepped-up-token")

        # Case 1: token + stepped-up-token as separate headers
        picked = self._dual_auth_pick(token, stepped_up)
        with self.client.get("/payments/api/dual-auth/header-check",
                             headers={k: v for k, v in picked.items() if v},
                             catch_response=True) as r:
            if r.status_code >= 400:
                r.failure(f"header-check failed: {r.status_code}")

        # Case 1b: base token via Authorization: Bearer, step-up via custom header
        picked = self._dual_auth_pick(token, stepped_up)
        bearer_headers = {}
        if picked["token"]:
            bearer_headers["Authorization"] = f"Bearer {picked['token']}"
        if picked["stepped-up-token"]:
            bearer_headers["stepped-up-token"] = picked["stepped-up-token"]
        with self.client.get("/payments/api/dual-auth/header-check-bearer",
                             headers=bearer_headers, catch_response=True) as r:
            if r.status_code >= 400:
                r.failure(f"header-check-bearer failed: {r.status_code}")

        # Case 1c: sensitive action -- alternates between the vulnerable path (base
        # token alone approves a fund transfer) and the properly step-up-authenticated one
        use_stepped_up = random.choice([True, False])
        sensitive_headers = {"stepped-up-token": stepped_up} if use_stepped_up else {"token": token}
        with self.client.post("/payments/api/dual-auth/header-check-sensitive-action",
                              json={"amount": {"value": random.randint(10000, 500000), "currency": "USD"},
                                    "to_account": f"ACC-{random.randint(100, 999)}"},
                              headers=sensitive_headers, catch_response=True) as r:
            if r.status_code >= 400:
                r.failure(f"header-check-sensitive-action failed: {r.status_code}")

        # Case 2: token + stepped-up-token as cookies, alongside a couple of unrelated ones
        picked = self._dual_auth_pick(token, stepped_up)
        cookies = {k: v for k, v in picked.items() if v}
        cookies.update({"_ga": "GA1.2.123456", "session_junk": "abc"})
        with self.client.get("/payments/api/dual-auth/cookie-check",
                             cookies=cookies, catch_response=True) as r:
            if r.status_code >= 400:
                r.failure(f"cookie-check failed: {r.status_code}")

        # Case 2b: same, buried in a large realistic decoy-cookie jar (some look-alike names)
        picked = self._dual_auth_pick(token, stepped_up)
        noisy_cookies = {k: v for k, v in picked.items() if v}
        noisy_cookies.update({
            "_ga": "GA1.2.123456", "_fbp": "fb.1.123", "_gid": "GA1.2.456",
            "WZRK_G": "abc123def456", "cto_bundle": "blob", "afUserId": "uuid-p",
            "session_auth_token_old": "decoy1", "sso_token_expired": "decoy2",
        })
        with self.client.get("/payments/api/dual-auth/cookie-check-noisy",
                             cookies=noisy_cookies, catch_response=True) as r:
            if r.status_code >= 400:
                r.failure(f"cookie-check-noisy failed: {r.status_code}")

        # Case 2c: cross-transport -- base token via cookie, step-up token via header
        use_stepped_up = random.choice([True, False])
        cross_cookies = {} if use_stepped_up else {"token": token}
        cross_headers = {"stepped-up-token": stepped_up} if use_stepped_up else {}
        with self.client.get("/payments/api/dual-auth/cookie-check-cross-transport",
                             cookies=cross_cookies, headers=cross_headers, catch_response=True) as r:
            if r.status_code >= 400:
                r.failure(f"cookie-check-cross-transport failed: {r.status_code}")

    #initializing user (logging in/applying coupon)
    def on_start(self):

        self.client.verify = os.environ.get("CRAPI_VERIFY_TLS", "").lower() in ("1", "true", "yes")
        
        self.merchant_id = random.choice(MERCHANT_IDS)

        self.set_name()
        self.set_password()
        self.set_number()
        self.set_email()

        with self.client.post("/identity/api/auth/signup", json={"email":self.email, "password":self.password, "name":self.name, "number":self.number}, catch_response=True) as response:
            if response.status_code >= 400:
                raise Exception("Could not sign up")
        with self.client.post("/identity/api/auth/login", json={"email":self.email, "password":self.password}, catch_response = True) as response:
            if response.status_code >= 400:
                raise Exception(f"Could not log in")
            else:
                login = response.json()
        self.client.headers["Authorization"] = login["type"] + " " + login["token"]
        
        #one-time API calls
        #apply coupon
        with self.client.post("/workshop/api/shop/apply_coupon", json={"amount":75, "coupon_code": "TRAC075"}, catch_response = True) as response:
            if response.status_code >= 400:
                print(f"Couldn't apply coupon: response {response.status_code}")

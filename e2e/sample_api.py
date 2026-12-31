"""A small orders API for Infuse's end-to-end test. It trusts Keycloak tokens, charges a payment service and stores orders."""
import json, os, urllib.request
import jwt, pg8000.native
from flask import Flask, jsonify, request

ISSUER = os.environ["KEYCLOAK_ISSUER"]
PAYMENTS = os.environ["PAYMENTS_URL"]
DB = dict(user=os.environ["PGUSER"], password=os.environ["PGPASSWORD"], host="127.0.0.1", port=int(os.environ["PGPORT"]), database=os.environ["PGDATABASE"])
app = Flask(__name__)
_jwks = None


def claims():
    """Validates the way a real API does: discovery, then JWKS, then an RS256 check of issuer and audience."""
    global _jwks
    if _jwks is None:
        with urllib.request.urlopen(f"{ISSUER}/.well-known/openid-configuration") as r:
            _jwks = jwt.PyJWKClient(json.load(r)["jwks_uri"])
    token = request.headers.get("Authorization", "").removeprefix("Bearer ")
    key = _jwks.get_signing_key_from_jwt(token).key
    return jwt.decode(token, key, algorithms=["RS256"], audience="orders-api", issuer=ISSUER)


@app.post("/orders")
def create():
    try:
        user = claims()
    except Exception as e:
        return jsonify(error=type(e).__name__), 401
    if "customer" not in user["realm_access"]["roles"]:
        return jsonify(error="forbidden"), 403
    body = request.get_json()
    pay = urllib.request.Request(f"{PAYMENTS}/v1/charges", json.dumps({"customer": user["preferred_username"], "qty": body["qty"]}).encode(), {"Content-Type": "application/json"})
    try:
        urllib.request.urlopen(pay)
    except urllib.error.HTTPError as e:
        return jsonify(error="payment refused"), 402
    db = pg8000.native.Connection(**DB)
    row = db.run("INSERT INTO orders(customer, item, qty) VALUES(:c, :i, :q) RETURNING id, status", c=user["preferred_username"], i=body["item"], q=body["qty"])[0]
    db.close()
    return jsonify(id=row[0], status=row[1], item=body["item"], qty=body["qty"]), 201


app.run(port=int(os.environ.get("API_PORT", 4190)), threaded=True)

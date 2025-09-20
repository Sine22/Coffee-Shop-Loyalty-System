# coffee_loyalty.py
# pip install redis
from redis import Redis
import time, secrets, string
from datetime import datetime

# --- Connection (adjust host/port if your Docker isn't local) ---
r = Redis(host="localhost", port=6379, decode_responses=True)

APP_NS = "coffee"  # namespace prefix to keep keys tidy


# ---------- Key helpers ----------
def k(*parts: str) -> str:
    """Build namespaced keys: coffee:<part>:<part>..."""
    return ":".join([APP_NS, *parts])


# ---------- Basic customer info ----------
def set_customer(username: str, full_name: str):
    """
    Store customer display name under a simple string key.
    (Could also use a Redis Hash; keeping it simple per your lab.)
    """
    r.set(k("customer", username), full_name)


def get_customer(username: str) -> str | None:
    return r.get(k("customer", username))


# ---------- Visit counter ----------
def add_visit(username: str) -> int:
    """Increment and return the new visit count for the user."""
    return r.incr(k("visits", username))


def get_visits(username: str) -> int:
    val = r.get(k("visits", username))
    return int(val) if val else 0


# ---------- Discount codes with TTL ----------
def _random_code(n: int = 8) -> str:
    alphabet = string.ascii_uppercase + string.digits
    return "".join(secrets.choice(alphabet) for _ in range(n))


def issue_discount(username: str, ttl_seconds: int = 10) -> str:
    """
    Create a single-use discount code that expires after ttl_seconds.
    We store:   coffee:discount:code:<CODE> -> <username> (with EX)
    This allows quick lookup on redemption and automatic expiry.
    """
    code = _random_code(8)
    key = k("discount", "code", code)
    # EX ensures it disappears automatically when TTL hits 0
    r.set(key, username, ex=ttl_seconds)
    # (Optional) remember that this user received this code (for audit)
    r.sadd(k("discount", "byuser", username), code)
    return code


def discount_ttl(code: str) -> int:
    """
    Return TTL seconds remaining.
    -2 = key does not exist, -1 = key exists but no TTL.
    """
    return r.ttl(k("discount", "code", code))


def redeem_discount(code: str) -> tuple[bool, str | None]:
    """
    Atomically redeem a code exactly once. GETDEL returns the value and deletes the key.
    Success -> (True, username)
    Failure (expired/nonexistent/already used) -> (False, None)
    """
    # Redis 6.2+ supports GETDEL; redis-py exposes it as getdel via execute_command.
    username = r.execute_command("GETDEL", k("discount", "code", code))
    return (username is not None, username)


# ---------- Optional: auto-reward every N visits ----------
def maybe_auto_reward(username: str, every: int = 5, ttl_seconds: int = 60) -> str | None:
    """
    If visits hit a multiple of 'every', issue a celebratory code.
    Returns the code if issued; None otherwise.
    """
    visits = get_visits(username)
    if visits > 0 and visits % every == 0:
        return issue_discount(username, ttl_seconds=ttl_seconds)
    return None


# ---------- Demo script (safe to run repeatedly) ----------
if __name__ == "__main__":
    # DEV/LAB ONLY: start with a clean DB to show behavior clearly
    r.flushdb()
    print("Connected to Redis. DB cleared.\n")

    # Step 2 – simple key/value for customer name
    set_customer("alice", "Alice Johnson")
    print("Customer ->", get_customer("alice"))

    # Step 3 – visits counter
    print("\nVisits before any increment:", get_visits("alice"))
    print("First visit ->", add_visit("alice"))
    print("Second visit ->", add_visit("alice"))
    print("Now stored in Redis:", get_visits("alice"))

    # Auto reward example on multiples of 5
    for _ in range(3):  # bring Alice to 5 total visits
        add_visit("alice")
    code5 = maybe_auto_reward("alice", every=5, ttl_seconds=30)
    if code5:
        print(f"\n🎉 5th-visit reward issued: {code5} (TTL ~{discount_ttl(code5)}s)")

    # Step 4 – temporary discount with 10-second TTL
    code = issue_discount("alice", ttl_seconds=10)
    print("\nNew discount code ->", code)
    print("TTL (seconds remaining) ->", discount_ttl(code))

    # Wait 11 seconds to demonstrate expiry
    print("Waiting 11s so the code expires...")
    time.sleep(11)
    print("After 11s, TTL ->", discount_ttl(code))  # should be -2 (no key)

    # Show single-use redemption (with a fresh code)
    code2 = issue_discount("alice", ttl_seconds=20)
    print("\nSingle-use code ->", code2, "(TTL ~", discount_ttl(code2), "s )")
    ok, user = redeem_discount(code2)
    print("Redeem now ->", ok, user)
    ok_again, user_again = redeem_discount(code2)
    print("Redeem again (should fail) ->", ok_again, user_again)
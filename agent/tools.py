"""Tools the agent can call. All state lives in a World, so every case is isolated."""
from .checks import COVERAGE


class TransientError(Exception):
    """Safe to retry."""


class World:
    def __init__(self, claim, vehicle, history=(), flaky=0):
        self.claim, self.vehicle, self.history = claim, vehicle, list(history)
        self.flaky = flaky  # reads that fail before one succeeds
        self.decision = None

    def _read(self, value):
        if self.flaky:
            self.flaky -= 1
            raise TransientError("dealer system timed out")
        return value

    def get_claim(self, claim_id):
        return self._read(self.claim if claim_id == self.claim["claim_id"] else None)

    def get_vehicle(self, vin):
        return self._read(self.vehicle if self.vehicle and self.vehicle["vin"] == vin else None)

    def get_coverage(self, op):
        return self._read(COVERAGE.get(op))

    def get_history(self, vin):
        return self._read(self.history if vin == self.claim["vin"] else [])

    def _decide(self, outcome, reason):
        self.decision = {"outcome": outcome, "reason": reason}
        return outcome

    def pay_claim(self, claim_id, amount_cents, cause, evidence):
        return self._decide("paid", cause)

    def reject_claim(self, claim_id, reason):
        return self._decide("rejected", reason)

    def request_info(self, claim_id, reason):
        return self._decide("info", reason)


READ = {"get_claim", "get_vehicle", "get_coverage", "get_history"}
WRITE = {"pay_claim", "reject_claim", "request_info"}

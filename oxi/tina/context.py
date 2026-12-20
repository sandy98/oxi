# -*- coding: utf-8 -*-

from contextvars import ContextVar

# Default to None rather than a shared mutable dict so out-of-request accesses
# can never contaminate global state across requests or tests.
current_session: ContextVar = ContextVar("current_session", default=None)

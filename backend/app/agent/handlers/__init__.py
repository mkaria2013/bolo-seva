"""The parts of the conversation engine, one module per kind of behaviour.

``app.agent.orchestrator.ConversationEngine`` is one class to its callers. Its
methods live here, grouped by what they do, so that a change to "how the form
is sent" or "how a correction works" is made in one short file:

* ``common``      what several parts share: the turn being built, the thresholds,
                  the "same as" helpers
* ``choice``      which bank and which service
* ``product``     the account or scheme explained before its form
* ``answer``      one box: reading the answer, holding it for a yes, writing it
* ``correction``  changing an answer, skipping a box, leaving the form
* ``optional``    the boxes the customer may add
* ``safety``      cross-checks, the OTP guard, the Aadhaar numbers to hide
* ``review``      consent, the read-back and the final yes
* ``delivery``    sending the finished form by WhatsApp or email
* ``reply``       building the reply and saving the session
* ``stats``       the audit trail and the impact numbers

Each module holds a mixin class. The engine inherits from all of them, so a
method calls another part as ``self._clear(...)`` exactly as it did when
everything was in one file. No module here imports ``app.agent.orchestrator``:
the orchestrator imports them, never the other way round. This file imports
nothing for the same reason.
"""

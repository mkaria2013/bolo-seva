"""The telephone network, behind one interface.

``base`` says what a telephony provider must do and has a fake one for tests.
``audio`` converts between the phone line's sound and the 16 kHz PCM the
speech providers want. ``vad`` hears when the caller has finished speaking.
``exotel`` is the one real provider.

Nothing in this package knows the conversation: that is ``app.channels.phone``.
"""

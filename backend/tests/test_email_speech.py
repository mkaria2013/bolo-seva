"""A spoken email address as speech-to-text really writes it.

Every "heard" line below came back from a live service (Sarvam or Gnani) on
9 December 2026 for an address said aloud in Gujarati or Hindi. Before, 4 of
32 such answers gave the address; the reader took none of the shapes where
the service writes "@" itself or joins a sign to a Gujarati word.
"""

from __future__ import annotations

import pytest

from app.language.email_speech import parse_spoken_email


@pytest.mark.parametrize(
    ("heard", "address"),
    [
        # signs joined to Gujarati words, and the sentence's own full stop after
        ("રમેશ.પટેલ@જીમેલ.કોમ.", "ramesh.patel@gmail.com"),
        ("મહેશ_પટેલ@આઉટલુક.કોમ.", "mahesh_patel@outlook.com"),
        ("રમેશ @ યાહૂ.કો.ઇન.", "ramesh@yahoo.co.in"),
        # a sign, a word for a sign, Gujarati and Latin in one answer
        ("રમેશ dot પટેલ @ gmail.com.", "ramesh.patel@gmail.com"),
        ("મહેશ underscore પટેલ @ outlook.com.", "mahesh_patel@outlook.com"),
        # "@" written and the rest of "at the rate" left behind
        ("રમેશ dot પટેલ @ the rate gmail dot com.", "ramesh.patel@gmail.com"),
        ("મહેશ_પટેલ @ the rate outlook.com.", "mahesh_patel@outlook.com"),
        ("મહેશ_પટેલ@ધ@આઉટલુક.કોમ.", "mahesh_patel@outlook.com"),
        ("રમેશ @ the rate yahoo.co.in", "ramesh@yahoo.co.in"),
        # the address inside a sentence
        ("મારું ઈમેલ રમેશ પટેલ 123@gmail.com છે.", "rameshpatel123@gmail.com"),
        ("મારું email રમેશ પટેલ 123@gmail.com છે.", "rameshpatel123@gmail.com"),
        # all in Gujarati words, a spelling of the service the list did not have
        ("સીતાશાહ એટ યાહુ ડોટ કોમ.", "sitashah@yahoo.com"),
        ("સીતા શાહ @yahoo.com.", "sitashah@yahoo.com"),
        ("કિરણ 90@gmail.com.", "kiran90@gmail.com"),
        # Hindi, with a danda at the end
        ("रमेश.पटेल@gmail.com।", "ramesh.patel@gmail.com"),
        ("ramesh.patel @ gmail.com।", "ramesh.patel@gmail.com"),
        ("मेरा ईमेल रमेश डॉट पटेल एट द रेट जीमेल डॉट कॉम है", "ramesh.patel@gmail.com"),
    ],
)
def test_an_address_is_read_as_the_services_write_it(heard: str, address: str) -> None:
    assert parse_spoken_email(heard) == address


@pytest.mark.parametrize(
    "heard",
    [
        "કિરણ 98.gmail.com.",  # the "at" was heard as a digit: no sign, so no address
        "મારું ઈમેલ છે",  # only the words around an address
        "રમેશ પટેલ",  # a name, not an address
        "@gmail.com",
        "રમેશ@",
    ],
)
def test_what_does_not_hold_an_address_is_still_refused(heard: str) -> None:
    assert parse_spoken_email(heard) is None


def test_a_name_in_gujarati_letters_is_written_as_the_form_writes_names() -> None:
    """A guess at the spelling: the agent reads it back letter by letter before it is used."""
    assert parse_spoken_email("પ્રગ્નેશ એટ ધ રેટ જીમેલ ડોટ કોમ") == "pragnesh@gmail.com"

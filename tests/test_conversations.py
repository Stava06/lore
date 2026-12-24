import unittest

from lore.conversations import MOST, about_the_words, around_the_change, show


def thread(day, by, text):
    return {"date": day, "channel": "c", "messages": [{"by": by, "text": text}]}


REASON = thread("2026-08-03", "lee", "Guests in Brazil do not give us a tax number")


class ConversationsTest(unittest.TestCase):
    def test_a_conversation_with_most_of_the_words_is_found(self):
        self.assertEqual(about_the_words([REASON], {"guest", "checkout", "brazil"}), [REASON])

    def test_one_common_word_is_not_enough(self):
        other = thread("2026-08-03", "lee", "The checkout page looks strange")
        self.assertEqual(about_the_words([other], {"guest", "checkout", "brazil"}), [])

    def test_the_author_wrote_about_it_just_before(self):
        found = around_the_change([REASON], "2026-08-04", {"lee"}, "Turn off guest checkout in BR")
        self.assertEqual(found, [REASON])

    def test_other_people_other_times_and_other_subjects_are_left_out(self):
        for day, people, subject in (("2026-08-04", {"dana"}, "Turn off guest checkout"),
                                     ("2026-12-04", {"lee"}, "Turn off guest checkout"),
                                     ("2026-08-04", {"lee"}, "Change timeout")):
            self.assertEqual(around_the_change([REASON], day, people, subject), [])

    def test_the_same_conversation_is_shown_once_and_the_list_is_short(self):
        many = [thread(f"2026-08-{n:02}", "lee", f"text {n}") for n in range(1, 10)]
        self.assertEqual(len(show([REASON], [REASON], {"lee": "Lee"})[0]), 1)
        shown, all_shown = show([], many, {})
        self.assertEqual((len(shown), all_shown), (MOST, False))

    def test_a_conversation_close_to_the_change_is_not_pushed_out(self):
        newer = [thread(f"2026-11-{n:02}", "dana", f"text {n}") for n in range(1, 10)]
        self.assertEqual(show([REASON], newer, {})[0][0]["date"], REASON["date"])


if __name__ == "__main__":
    unittest.main()

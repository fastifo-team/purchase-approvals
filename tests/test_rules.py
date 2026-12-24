"""The rules of approval, one by one."""
import unittest
from datetime import date

import rules
from rules import Person

SALMA = Person(1, "Salma", "employee", "Workshop")
DRISS = Person(2, "Driss", "manager", "Workshop")
CLAIRE = Person(3, "Claire", "manager", "Shop")
OMAR = Person(4, "Omar", "finance", "Office")
HIND = Person(5, "Hind", "director", "Office")
TEAM = {p.id: p for p in (SALMA, DRISS, CLAIRE, OMAR, HIND)}
PLENTY = 100_000_00


def names(total, requester, budget_left=PLENTY):
    return [stage.person.name for stage in rules.approval_path(total, budget_left, requester, TEAM)]


class Path(unittest.TestCase):
    def test_the_amount_decides_how_far_it_goes(self):
        self.assertEqual(names(500_00, SALMA), ["Driss"])
        self.assertEqual(names(500_01, SALMA), ["Driss", "Omar"])
        self.assertEqual(names(5_000_00, SALMA), ["Driss", "Omar"])
        self.assertEqual(names(5_000_01, SALMA), ["Driss", "Omar", "Hind"])

    def test_over_budget_always_reaches_the_director(self):
        self.assertEqual(names(120_00, SALMA, budget_left=100_00), ["Driss", "Omar", "Hind"])

    def test_the_manager_is_the_one_of_the_department(self):
        lucas = Person(6, "Lucas", "employee", "Shop")
        self.assertEqual(names(100_00, lucas), ["Claire"])

    def test_nobody_approves_their_own_request(self):
        self.assertEqual(names(100_00, DRISS), ["Hind"])
        self.assertEqual(names(900_00, DRISS), ["Omar"])
        self.assertEqual(names(900_00, OMAR), ["Hind"])
        self.assertEqual(names(9_000_00, HIND), ["Omar"])


class Absence(unittest.TestCase):
    today = date(2026, 12, 23)

    def decides(self, people, person_id, requester_id=1):
        team = {p.id: p for p in people}
        return rules.who_decides(team[person_id], requester_id, team, self.today).id

    def test_someone_stands_in_until_the_return(self):
        away = Person(2, "Driss", "manager", "Workshop", self.today, delegate_id=3)
        back = Person(2, "Driss", "manager", "Workshop", date(2026, 12, 22), delegate_id=3)
        self.assertEqual(self.decides([away, CLAIRE], 2), 3)
        self.assertEqual(self.decides([back, CLAIRE], 2), 2)

    def test_the_requester_never_stands_in(self):
        away = Person(2, "Driss", "manager", "Workshop", self.today, delegate_id=1)
        self.assertEqual(self.decides([away, SALMA], 2), 2)

    def test_two_people_standing_in_for_each_other(self):
        one = Person(2, "Driss", "manager", "Workshop", self.today, delegate_id=3)
        two = Person(3, "Claire", "manager", "Shop", self.today, delegate_id=2)
        self.assertEqual(self.decides([one, two], 2), 3)


class Time(unittest.TestCase):
    def test_weekends_do_not_count(self):
        friday, monday = date(2026, 12, 18), date(2026, 12, 21)
        self.assertEqual(rules.working_days(friday, monday), 1)
        self.assertEqual(rules.working_days(friday, date(2026, 12, 20)), 0)
        self.assertFalse(rules.is_late(friday, date(2026, 12, 22)))
        self.assertTrue(rules.is_late(friday, date(2026, 12, 23)))

    def test_approvals_stand_unless_the_purchase_changed(self):
        self.assertTrue(rules.approvals_stand(100, 90, same_supplier=True))
        self.assertFalse(rules.approvals_stand(100, 101, same_supplier=True))
        self.assertFalse(rules.approvals_stand(100, 90, same_supplier=False))


if __name__ == "__main__":
    unittest.main()

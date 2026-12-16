"""Regression test for the Drive `User` after_insert hook signature introspection.

`drive/drive/utils/users.py::assign_drive_role_and_create_settings` annotated its
`user` parameter as `User` without importing it. Frappe introspects every doc-event
handler's signature via `inspect.signature()` (`_accepts_method_argument`,
frappe/model/document.py), so on EVERY `User.insert` the unresolved annotation was
evaluated and raised `NameError: name 'User' is not defined` — breaking all user
creation (and any app install that seeds a User) on sites with drive installed.

The fix makes annotations non-evaluating (`from __future__ import annotations`) plus
a `TYPE_CHECKING` import, so `inspect.signature()` sees a lazy string and never
evaluates `User`.

This test reproduces the exact broken introspection — `inspect.signature()` on the
handler — which deterministically raised before the fix and succeeds after. It
creates no documents (so it leaves no data and does not depend on ERPNext test
records). The hook's runtime side effects (Drive User role + Drive Settings on a new
User) are verified separately via the dev console — see issue PR-Foundry/framework#40.
"""

import inspect
import unittest

import frappe
from frappe.tests import IntegrationTestCase

from drive.utils.users import assign_drive_role_and_create_settings


class TestDriveUserHookSignature(unittest.TestCase):
    def test_signature_introspection_does_not_raise_nameerror(self):
        # Before the fix this raised `NameError: name 'User' is not defined` — the
        # exact failure Frappe hit in _accepts_method_argument on every User.insert.
        # Letting it raise here IS the pre-fix regression signal.
        sig = inspect.signature(assign_drive_role_and_create_settings)

        # The `user` annotation must be a lazy string (PEP 563), not an evaluated name.
        self.assertEqual(sig.parameters["user"].annotation, "User")
        self.assertIn("method", sig.parameters)


class TestDriveSettingsLinksByUserName(IntegrationTestCase):
    """PR-Foundry/framework#449: the hook linked `Drive Settings.user` by email.

    `Drive Settings.user` links to User by NAME. A user whose ID is not their email
    (frappe's `test_user(generated_id=True)`) failed to insert with LinkValidationError.
    """

    def test_settings_row_links_to_user_name_when_name_differs_from_email(self):
        first_name = frappe.generate_hash(length=8)
        email = f"{first_name}@example.com"
        name = frappe.generate_hash(length=10)
        user = frappe.new_doc("User", send_welcome_email=0, email=email, first_name=first_name)
        user.flags.skip_email_from_name = True
        try:
            user.insert(set_name=name)
            self.assertNotEqual(user.name, user.email)

            self.assertTrue(frappe.db.exists("Drive Settings", {"user": user.name}))
            self.assertEqual(frappe.db.get_value("User", name, "email"), email)
            self.assertIn("Drive User", frappe.get_roles(name))
        finally:
            frappe.db.delete("Drive Settings", {"user": ["in", [name, email]]})
            if frappe.db.exists("User", name):
                frappe.delete_doc("User", name, force=True, ignore_permissions=True)


class TestDriveHookLeavesCallerUserCurrent(IntegrationTestCase):
    """PR-Foundry/framework#451: the hook re-saved the User, so the caller's object went
    stale and portal sign_up (insert, then add_roles) raised TimestampMismatchError."""

    def test_add_roles_after_insert_on_same_object(self):
        email = f"{frappe.generate_hash(length=8)}@example.test"
        user = frappe.get_doc(
            {"doctype": "User", "email": email, "first_name": "Probe", "user_type": "Website User", "send_welcome_email": 0}
        )
        try:
            user.insert(ignore_permissions=True)
            user.add_roles("Customer")  # raised TimestampMismatchError before the fix

            roles = frappe.get_roles(user.name)
            self.assertIn("Drive User", roles)
            self.assertIn("Customer", roles)
            self.assertEqual(frappe.db.count("Has Role", {"parent": user.name, "role": "Drive User"}), 1)
            self.assertTrue(frappe.db.exists("Drive Settings", {"user": user.name}))
        finally:
            frappe.db.delete("Drive Settings", {"user": email})
            frappe.db.delete("Has Role", {"parent": email})
            if frappe.db.exists("User", email):
                frappe.delete_doc("User", email, force=True, ignore_permissions=True)
            frappe.db.commit()

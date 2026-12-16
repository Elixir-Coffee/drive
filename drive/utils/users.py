from __future__ import annotations

import os
from typing import TYPE_CHECKING

import frappe
import requests
from frappe.rate_limiter import rate_limit
from frappe.utils import now

if TYPE_CHECKING:
    from frappe.core.doctype.user.user import User


def mark_as_viewed(entity):
    return
    if (
        frappe.session.user == "Guest"
        or not frappe.has_permission(doctype="Drive Entity Log", ptype="create", user=frappe.session.user)
        or entity.is_folder
    ):
        return

    entity_log = frappe.db.get_value("Drive Entity Log", {"entity_name": entity.name, "user": frappe.session.user})
    if entity_log:
        frappe.db.set_value("Drive Entity Log", entity_log, "last_interaction", now(), update_modified=False)
        return
    doc = frappe.new_doc("Drive Entity Log")
    doc.entity_name = entity.name
    doc.user = frappe.session.user
    doc.last_interaction = now()
    doc.insert()
    return doc


def generate_otp():
    """Generates a cryptographically secure random OTP"""

    return int.from_bytes(os.urandom(5), byteorder="big") % 900000 + 100000


def get_country_info():
    ip = frappe.local.request_ip

    def _get_country_info():
        fields = [
            "status",
            "message",
            "continent",
            "continentCode",
            "country",
            "countryCode",
            "region",
            "regionName",
            "city",
            "district",
            "zip",
            "lat",
            "lon",
            "timezone",
            "offset",
            "currency",
            "isp",
            "org",
            "as",
            "asname",
            "reverse",
            "mobile",
            "proxy",
            "hosting",
            "query",
        ]

        try:
            res = requests.get(f"https://pro.ip-api.com/json/{ip}?fields={','.join(fields)}")
            data = res.json()
            if data.get("status") != "fail":
                return data
        except Exception:
            pass

        return {}

    return frappe.cache().hget("ip_country_map", ip, generator=_get_country_info)



def assign_drive_role_and_create_settings(user: User, method: str) -> None:
    """Assign the "Meet User" role to a newly created User."""
    role_name = "Drive User"
    user_name = user.name

    if not user_name or user_name in ("Guest", "Administrator"):
        return

    if not frappe.db.exists("Role", role_name):
        frappe.get_doc({"doctype": "Role", "role_name": role_name}).insert(ignore_permissions=True)

    # Give the role without saving the User: a save moves `modified`, so the caller's own
    # User object (portal sign_up inserts, then add_roles) would raise TimestampMismatchError.
    # The row is also appended in memory, otherwise the caller's next save would delete it
    # as a child it does not know about.
    if not any(r.role == role_name for r in user.get("roles", [])):
        row = user.append("roles", {"role": role_name})
        row.db_insert()

    frappe.get_doc({"doctype": "Drive Settings", "user": user_name}).insert(ignore_permissions=True)

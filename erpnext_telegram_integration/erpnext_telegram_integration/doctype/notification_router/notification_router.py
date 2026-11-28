# -*- coding: utf-8 -*-
import frappe
from frappe import _
import os
import asyncio
import telegram


def send_payment_notification(customer_user, payment_doc):
    """
    Send payment update to customer via SMS + Telegram (if opted in).
    """
    # Get customer contact info
    contact = frappe.db.get_value("Contact", {"user": customer_user}, 
        ["mobile_no", "phone", "first_name"], as_dict=True)
    
    phone = contact.mobile_no or contact.phone if contact else None
    first_name = contact.first_name or "Customer" if contact else "Customer"
    
    # Build message
    message = f"""Dear {first_name},

Your payment of {payment_doc.currency} {payment_doc.amount} has been received.

Reference: {payment_doc.name}
Date: {payment_doc.posting_date}
Status: {payment_doc.status}

Thank you for your payment.
"""
    
    # 1. SMS (always)
    if phone:
        try:
            from frappe.core.doctype.sms_settings.sms_settings import send_sms
            send_sms(receiver_list=[phone], msg=message[:1600])
        except Exception as e:
            frappe.log_error(f"SMS failed for {customer_user}: {str(e)}")
    
    # 2. Telegram (if paired)
    _send_telegram_if_paired(customer_user, message, payment_doc)


def send_token_request(customer_user, token_amount, due_date):
    """
    Send payment token/request to customer.
    """
    contact = frappe.db.get_value("Contact", {"user": customer_user}, 
        ["mobile_no", "phone", "first_name"], as_dict=True)
    
    phone = contact.mobile_no or contact.phone if contact else None
    first_name = contact.first_name or "Customer" if contact else "Customer"
    
    message = f"""Dear {first_name},

Payment token request: {token_amount}

Due Date: {due_date}
Reference: Please use your customer ID when making payment.

Click here to pay: [PAYMENT_LINK_PLACEHOLDER]

Thank you.
"""
    
    # SMS
    if phone:
        try:
            from frappe.core.doctype.sms_settings.sms_settings import send_sms
            send_sms(receiver_list=[phone], msg=message[:1600])
        except Exception as e:
            frappe.log_error(f"SMS failed for {customer_user}: {str(e)}")
    
    # Telegram
    _send_telegram_if_paired(customer_user, message)


def _send_telegram_if_paired(user, message, reference_doc=None):
    """Send Telegram message if user is paired."""
    tus = frappe.db.get_value("Telegram User Settings", 
        {"telegram_user": user, "telegram_chat_id": ["is", "set"]},
        ["name", "telegram_chat_id", "telegram_settings"], as_dict=True)
    
    if not tus:
        return  # Not paired, skip silently
    
    token = frappe.db.get_value("Telegram Settings", tus.telegram_settings, "telegram_token")
    
    # Check if external (Customer role profile)
    is_external = _is_external_user(tus.name)
    
    # For external users, strip any ERPNext URLs from message
    if is_external:
        import re
        message = re.sub(r'https?://\S+', '[Link removed]', message)
    
    # Send
    try:
        asyncio.run(_send_async(token, tus.telegram_chat_id, message))
    except Exception as e:
        frappe.log_error(f"Telegram failed for {user}: {str(e)}")


async def _send_async(token, chat_id, message):
    bot = telegram.Bot(token=token)
    try:
        await bot.initialize()
        await bot.send_message(chat_id=chat_id, text=message)
    finally:
        await bot.shutdown()


def _is_external_user(telegram_user_settings_name):
    """Check if user is external (Customer)."""
    party = frappe.db.get_value("Telegram User Settings", telegram_user_settings_name, "party")
    linked_doc = frappe.db.get_value("Telegram User Settings", telegram_user_settings_name, "telegram_user")
    
    if party == "Customer":
        return True
    if party == "Employee":
        return False
    
    if party == "User" and linked_doc:
        user = frappe.get_doc("User", linked_doc)
        if user.role_profile_name:
            return user.role_profile_name == "Customer"
        return 'Customer' in [r.role for r in user.roles]
    
    return False

from frappe.model.document import Document


class NotificationRouter(Document):
	"""Controller class so migrate keeps this DocType (without it, remove_orphan_doctypes deletes the record).
	The whitelisted API functions above are unchanged."""

	pass

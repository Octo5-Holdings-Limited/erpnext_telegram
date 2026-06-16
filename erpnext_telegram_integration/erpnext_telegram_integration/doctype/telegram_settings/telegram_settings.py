# -*- coding: utf-8 -*-
from __future__ import unicode_literals
import frappe
import telegram
import asyncio
import os
import tempfile
import re
from frappe.model.document import Document
from frappe.utils import get_url_to_form
from frappe.utils.data import quoted
from frappe import _
from bs4 import BeautifulSoup


class TelegramSettings(Document):
    pass


@frappe.whitelist()
def send_to_telegram(telegram_user, message, reference_doctype=None, reference_name=None, attachment=None):
    """
    Send a Telegram message to a configured user.
    v22.7 compatible. Auto-detects external users by Role Profile / Roles.
    """
    space = "\n" * 2
    
    telegram_chat_id = frappe.db.get_value('Telegram User Settings', telegram_user, 'telegram_chat_id')
    telegram_settings_name = frappe.db.get_value('Telegram User Settings', telegram_user, 'telegram_settings')
    telegram_token = frappe.db.get_value('Telegram Settings', telegram_settings_name, 'telegram_token')
    
    if not telegram_chat_id:
        frappe.throw(_("No Telegram Chat ID found for user: {0}").format(telegram_user))
    if not telegram_token:
        frappe.throw(_("No Telegram Token found for settings: {0}").format(telegram_settings_name))
    
    # Auto-detect external user
    is_external = _is_external_user(telegram_user)
    
    # Clean HTML
    if message:
        message = _clean_html(message)
    
    # Build message
    pdf_path = None
    
    if reference_doctype and reference_name:
        # Only add ERPNext link for INTERNAL users
        if not is_external:
            doc_url = get_url_to_form(reference_doctype, reference_name)
            telegram_doc_link = _("See the document at {0}").format(doc_url)
            message = message + space + str(telegram_doc_link)
        
        # Handle attachment
        if attachment:
            if isinstance(attachment, str):
                attachment = int(attachment)
            elif attachment:
                attachment = 1
            
            if attachment == 1:
                if is_external:
                    # External: generate PDF file for attachment
                    pdf_path = _generate_pdf_path(reference_doctype, reference_name)
                else:
                    # Internal: include PDF link
                    attachment_url = get_url_for_telegram(reference_doctype, reference_name)
                    message = message + space + attachment_url
    
    else:
        message = space + str(message) + space
    
    # Send
    asyncio.run(_send_async(telegram_token, telegram_chat_id, message, pdf_path))


def _is_external_user(telegram_user_settings_name):
    """
    Determine if user is external based on Role Profile or Roles.
    External = Customer (resident). Internal = Employee, etc.
    """
    party = frappe.db.get_value('Telegram User Settings', telegram_user_settings_name, 'party')
    linked_doc = frappe.db.get_value('Telegram User Settings', telegram_user_settings_name, 'telegram_user')
    
    if party == 'Customer':
        return True
    if party == 'Employee':
        return False
    
    if party == 'User' and linked_doc:
        user = frappe.get_doc('User', linked_doc)
        if user.role_profile_name:
            return user.role_profile_name == 'Customer'
        return 'Customer' in [r.role for r in user.roles]
    
    return False


async def _send_async(token, chat_id, message, pdf_path=None):
    """v22.7: Bot directly with initialize/shutdown."""
    bot = telegram.Bot(token=token)
    try:
        await bot.initialize()
        await bot.send_message(chat_id=chat_id, text=message)
        
        if pdf_path and os.path.exists(pdf_path):
            with open(pdf_path, 'rb') as f:
                await bot.send_document(chat_id=chat_id, document=f, caption=_('Document'))
    finally:
        await bot.shutdown()


def _clean_html(message):
    """Strip HTML and clean whitespace."""
    if not message:
        return ''
    soup = BeautifulSoup(message, 'html.parser')
    text = soup.get_text('\n')
    lines = [line.strip() for line in text.split('\n') if line.strip()]
    return '\n'.join(lines)


def _generate_pdf_path(doctype, name):
    """Generate PDF file for Telegram document attachment."""
    try:
        from frappe.utils.pdf import get_pdf
        doc = frappe.get_doc(doctype, name)
        html = frappe.get_print(doctype, name, doc=doc)
        pdf_content = get_pdf(html)
        
        fd, path = tempfile.mkstemp(suffix='.pdf', prefix='erpnext_')
        with os.fdopen(fd, 'wb') as tmp:
            tmp.write(pdf_content)
        return path
    except Exception as e:
        frappe.log_error(f'PDF generation failed: {str(e)}')
        return None


def get_url_for_telegram(doctype, name):
    """Signed URL for PDF download."""
    doc = frappe.get_doc(doctype, name)
    return '{url}/api/method/erpnext_telegram_integration.get_pdf.pdf?doctype={doctype}&name={name}&key={key}'.format(
        url=frappe.utils.get_url(),
        doctype=quoted(doctype),
        name=quoted(name),
        key=doc.get_signature()
    )
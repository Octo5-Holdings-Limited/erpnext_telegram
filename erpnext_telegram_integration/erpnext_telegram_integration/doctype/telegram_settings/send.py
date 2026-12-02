# -*- coding: utf-8 -*-
from __future__ import unicode_literals 
import frappe
import telegram
import asyncio
import json
from frappe.model.document import Document
from frappe.utils import get_url_to_form
from frappe import _
from werkzeug.urls import url_fix
from urllib.parse import quote, urlencode, urlparse


class ToObject(object):
    def __init__(self, data):
        self.__dict__ = json.loads(data)


# No longer exposed (2026-11-30): it let anyone make the bot message any linked user.
def send(*args, **kwargs):
    r = frappe.request
    uri = url_fix(r.url.replace("+", " "))
    http_method = r.method
    body = r.get_data()
    headers = r.headers

    space = "\n" * 2
    message = ""

    if body:
        data = body.decode('utf-8')
        msgs = ToObject(data)
        atr_list = list(msgs.__dict__)

        for atr in atr_list:
            if getattr(msgs, atr):
                message = message + atr + ":  " + getattr(msgs, atr) + space

        headers_list = list(headers)
        message = str(headers_list[0]) + space + message
    else:
        message = str(headers)

    target_user = frappe.form_dict.get('telegram_user') or 'ahmed@ahmed.com-ErpTotorxBot'
    
    telegram_chat_id = frappe.db.get_value('Telegram User Settings', target_user, 'telegram_chat_id')
    telegram_settings = frappe.db.get_value('Telegram User Settings', target_user, 'telegram_settings')
    telegram_token = frappe.db.get_value('Telegram Settings', telegram_settings, 'telegram_token')

    if not telegram_chat_id or not telegram_token:
        frappe.throw(_("Telegram user not configured: {0}").format(target_user))

    message = space + str(message) + space
    asyncio.run(_send_webhook_message(telegram_token, telegram_chat_id, message))


async def _send_webhook_message(token, chat_id, message):
    """v22.7: Use Bot directly with explicit initialize/shutdown."""
    bot = telegram.Bot(token=token)
    try:
        await bot.initialize()
        await bot.send_message(chat_id=chat_id, text=message)
    finally:
        await bot.shutdown()
# -*- coding: utf-8 -*-
from __future__ import unicode_literals
import frappe
import asyncio
import telegram
import binascii
import os
from frappe.model.document import Document
from frappe import _


class TelegramUserSettings(Document):
    
    def validate(self):
        pass

    def get_token_settings(self):
        return frappe.db.get_value('Telegram Settings', self.telegram_settings, 'telegram_token')


@frappe.whitelist()
def generate_telegram_token(is_group_chat):
    if int(is_group_chat) == 1:
        return '/' + binascii.hexlify(os.urandom(19)).decode()
    else:
        return binascii.hexlify(os.urandom(20)).decode()


@frappe.whitelist()
def get_chat_id_button(telegram_token, telegram_settings):
    telegram_token_bot = frappe.db.get_value('Telegram Settings', telegram_settings, 'telegram_token')
    if not telegram_token_bot:
        frappe.throw(_('Telegram Settings not found'))
    
    chat_id = asyncio.run(_get_chat_id_async(telegram_token_bot, telegram_token))
    
    if chat_id:
        # Update the Telegram User Settings
        tus_list = frappe.get_all('Telegram User Settings',
            filters={'telegram_token': telegram_token},
            fields=['name', 'telegram_user'])
        
        if tus_list:
            tus = tus_list[0]
            frappe.db.set_value('Telegram User Settings', tus.name, {
                'telegram_chat_id': str(chat_id),
                'telegram_token': ''  # Clear for security
            })
        
        return str(chat_id)
    else:
        frappe.msgprint(_('No chat ID found. Please make sure you sent the code in Telegram.'))


async def _get_chat_id_async(telegram_token_bot, telegram_token):
    """v22.7: Bot directly."""
    bot = telegram.Bot(token=telegram_token_bot)
    try:
        await bot.initialize()
        updates = await bot.get_updates(limit=100)
        for u in updates:
            if not u.message or not u.message.text:
                continue
            message_text = u.message.text.strip()
            # Handle both plain tokens and /start command
            if message_text == telegram_token or message_text == f'/start {telegram_token}':
                return u.message.chat_id
    finally:
        await bot.shutdown()
    return None
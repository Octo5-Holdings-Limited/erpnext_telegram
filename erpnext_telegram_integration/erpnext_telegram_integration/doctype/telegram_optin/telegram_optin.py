# apps/erpnext_telegram_integration/erpnext_telegram_integration/doctype/telegram_optin/telegram_optin.py

import frappe
from frappe import _
import asyncio
import telegram
import binascii
import os


@frappe.whitelist(allow_guest=True)
def get_telegram_deep_link(user_email=None, customer_id=None):
    """Generate deep link for Telegram pairing."""
    user = None
    
    if user_email:
        user = frappe.db.get_value('User', {'email': user_email}, 'name')
    elif customer_id:
        user = frappe.db.get_value('Customer', customer_id, 'user')
    
    if not user:
        frappe.throw(_('User not found'))
    
    existing = frappe.db.exists('Telegram User Settings', {
        'telegram_user': user,
        'telegram_chat_id': ['is', 'set']
    })
    
    if existing:
        return {
            'status': 'already_paired',
            'message': _('Telegram already enabled')
        }
    
    token = binascii.hexlify(os.urandom(20)).decode()
    
    default_bot = frappe.db.get_value('Telegram Settings', {}, 'name', order_by='creation desc')
    if not default_bot:
        frappe.throw(_('No Telegram Settings found'))
    
    tus_name = f'{user}-{default_bot}'
    
    if not frappe.db.exists('Telegram User Settings', tus_name):
        doc = frappe.new_doc('Telegram User Settings')
        doc.party = 'User'
        doc.telegram_user = user
        doc.telegram_settings = default_bot
        doc.telegram_token = token
        doc.insert(ignore_permissions=True)
    else:
        frappe.db.set_value('Telegram User Settings', tus_name, 'telegram_token', token)
    
    bot_name = frappe.db.get_value('Telegram Settings', default_bot, 'bot_name')
    
    return {
        'status': 'success',
        'deep_link': f'https://t.me/{bot_name}?start={token}',
        'token': token,
        'bot_name': bot_name
    }


@frappe.whitelist(allow_guest=True)
def check_pairing_status(user_email=None):
    """Check if user has completed Telegram pairing."""
    user = frappe.db.get_value('User', {'email': user_email}, 'name')
    if not user:
        return {'paired': False}
    
    chat_id = frappe.db.get_value('Telegram User Settings', 
        {'telegram_user': user}, 'telegram_chat_id')
    
    return {
        'paired': bool(chat_id),
        'chat_id': chat_id
    }


@frappe.whitelist(allow_guest=True)
def handle_telegram_webhook():
    """Called by Telegram when user messages the bot."""
    import json
    
    data = frappe.request.get_json()
    
    if not data or not data.get('message'):
        return {'ok': True}
    
    message = data['message']
    chat_id = message['chat']['id']
    text = message.get('text', '').strip()
    
    # Extract token from /start TOKEN
    token = text.replace('/start ', '').strip() if text.startswith('/start') else text
    
    # Find matching Telegram User Settings
    tus_list = frappe.get_all('Telegram User Settings',
        filters={'telegram_token': token},
        fields=['name', 'telegram_user'])
    
    if tus_list:
        tus = tus_list[0]
        frappe.db.set_value('Telegram User Settings', tus.name, {
            'telegram_chat_id': str(chat_id),
            'telegram_token': ''
        })
        frappe.db.commit()
        
        # Send welcome message
        asyncio.run(_send_welcome(chat_id))
    
    return {'ok': True}


async def _send_welcome(chat_id):
    """Send welcome message to newly paired user."""
    default_bot = frappe.db.get_value('Telegram Settings', {}, 'name', order_by='creation desc')
    token = frappe.db.get_value('Telegram Settings', default_bot, 'telegram_token')
    
    bot = telegram.Bot(token=token)
    try:
        await bot.initialize()
        await bot.send_message(
            chat_id=chat_id,
            text='✅ You are now registered for Octo5 notifications!\n\nYou will receive payment updates and important announcements here.'
        )
    finally:
        await bot.shutdown()
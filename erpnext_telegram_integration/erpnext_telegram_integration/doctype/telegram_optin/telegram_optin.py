# -*- coding: utf-8 -*-
import frappe
from frappe import _
import binascii
import os
import asyncio
import telegram


def _get_current_user():
    """Get the currently authenticated user from session.
    Works with both Cookie (sid) and API Key (Authorization: token) auth."""
    user = frappe.session.user
    if not user or user == 'Guest':
        return None
    return user


@frappe.whitelist(allow_guest=False)
def get_telegram_deep_link():
    """
    Generate deep link for Telegram pairing.
    Uses ONLY frappe.session.user from the authenticated request.
    NO parameters accepted.
    """
    user = _get_current_user()
    if not user:
        frappe.throw(
            _('Authentication required. Please log in to enable Telegram notifications.'),
            title=_('Authentication Required')
        )

    # Check if already paired
    existing = frappe.db.exists('Telegram User Settings', {
        'telegram_user': user,
        'telegram_chat_id': ['is', 'set']
    })

    if existing:
        return {
            'status': 'already_paired',
            'message': _('Telegram already enabled')
        }

    # Generate token
    token = binascii.hexlify(os.urandom(20)).decode()

    # Get default bot
    default_bot = frappe.db.get_value('Telegram Settings', {}, 'name', order_by='creation desc')
    if not default_bot:
        frappe.throw(_('No Telegram Settings found. Please configure a bot first.'))

    # Get or create Telegram User Settings
    existing_tus = frappe.db.get_value('Telegram User Settings',
        {'telegram_user': user, 'telegram_settings': default_bot}, 'name')

    if not existing_tus:
        doc = frappe.new_doc('Telegram User Settings')
        doc.party = 'User'
        doc.telegram_user = user
        doc.telegram_settings = default_bot
        doc.telegram_token = token
        doc.insert(ignore_permissions=True)
    else:
        frappe.db.set_value('Telegram User Settings', existing_tus, 'telegram_token', token)

    bot_name = frappe.db.get_value('Telegram Settings', default_bot, 'bot_name')

    return {
        'status': 'success',
        'deep_link': f'https://t.me/{bot_name}?start={token}',
        'token': token,
        'bot_name': bot_name
    }


@frappe.whitelist(allow_guest=False)
def check_pairing_status():
    """
    Check if the currently logged-in user has completed Telegram pairing.
    Uses ONLY frappe.session.user. NO parameters accepted.
    """
    user = _get_current_user()
    if not user:
        return {'paired': False}

    chat_id = frappe.db.get_value('Telegram User Settings',
        {'telegram_user': user}, 'telegram_chat_id')

    return {
        'paired': bool(chat_id),
        'chat_id': chat_id
    }


@frappe.whitelist(allow_guest=False)
def opt_out_telegram():
    """
    Opt out of Telegram notifications.
    DELETES the Telegram User Settings record entirely for the authenticated user.
    Uses ONLY frappe.session.user. NO parameters accepted.
    """
    user = _get_current_user()
    if not user:
        frappe.throw(
            _('You must be logged in to manage Telegram notifications.'),
            title=_('Authentication Required')
        )

    # Find the user's Telegram User Settings
    tus_list = frappe.get_all('Telegram User Settings',
        filters={'telegram_user': user},
        fields=['name', 'telegram_chat_id', 'telegram_settings'])

    if not tus_list:
        return {
            'status': 'not_found',
            'message': _('No Telegram settings found for this user.')
        }

    tus = tus_list[0]

    # Send farewell message BEFORE deleting the record
    if tus.telegram_chat_id:
        bot_token = frappe.db.get_value('Telegram Settings', tus.telegram_settings, 'telegram_token')
        if bot_token:
            try:
                asyncio.run(_send_opt_out_message(bot_token, tus.telegram_chat_id))
            except Exception as e:
                frappe.log_error(f'Failed to send opt-out message: {str(e)}')

    # DELETE the record entirely — this is the key fix
    frappe.delete_doc('Telegram User Settings', tus.name, ignore_permissions=True)
    frappe.db.commit()

    return {
        'status': 'success',
        'message': _('You have been unsubscribed from Telegram notifications.')
    }


async def _send_opt_out_message(bot_token, chat_id):
    """Send opt-out confirmation to user on Telegram."""
    bot = telegram.Bot(token=bot_token)
    try:
        await bot.initialize()
        await bot.send_message(
            chat_id=chat_id,
            text=_('You have unsubscribed from Octo5 Telegram notifications. To re-enable, use the OEManager app.')
        )
    finally:
        await bot.shutdown()


@frappe.whitelist(allow_guest=True)
def handle_telegram_webhook():
    """Called by Telegram when user messages the bot."""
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
        fields=['name', 'telegram_user', 'telegram_settings'])

    if tus_list:
        tus = tus_list[0]
        frappe.db.set_value('Telegram User Settings', tus.name, {
            'telegram_chat_id': str(chat_id),
            'telegram_token': ''
        })
        frappe.db.commit()

        # Send welcome message
        bot_token = frappe.db.get_value('Telegram Settings', tus.telegram_settings, 'telegram_token')
        if bot_token:
            asyncio.run(_send_welcome_message(bot_token, chat_id))

    return {'ok': True}


async def _send_welcome_message(bot_token, chat_id):
    bot = telegram.Bot(token=bot_token)
    try:
        await bot.initialize()
        await bot.send_message(
            chat_id=chat_id,
            text='✅ You are now registered for Octo5 notifications!'
        )
    finally:
        await bot.shutdown()

from frappe.model.document import Document


class TelegramOptin(Document):
	"""Controller class so migrate keeps this DocType (without it, remove_orphan_doctypes deletes the record).
	The whitelisted API functions above are unchanged."""

	pass

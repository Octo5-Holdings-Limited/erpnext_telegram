# -*- coding: utf-8 -*-
import frappe
from frappe import _
import binascii
import hmac
import re
import os
import asyncio
import telegram
import requests
from frappe.utils import add_to_date, get_datetime, now_datetime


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


# Pairing codes come from get_telegram_deep_link: 40 hex characters, sent by Telegram as "/start <code>".
PAIRING_MESSAGE = re.compile(r"^/start\s+([0-9a-f]{40})$")
PAIRING_CODE_HOURS = 24


def _bot_token(settings_name=None):
    if not settings_name:
        settings_name = frappe.db.get_value('Telegram Settings', {}, 'name', order_by='creation desc')
    return frappe.db.get_value('Telegram Settings', settings_name, 'telegram_token') if settings_name else None


def _reply(bot_token, chat_id, text):
    if not bot_token:
        return
    try:
        requests.post(
            f'https://api.telegram.org/bot{bot_token}/sendMessage',
            json={'chat_id': chat_id, 'text': text},
            timeout=10,
        )
    except Exception:
        frappe.log_error(title='Telegram webhook reply failed')


@frappe.whitelist(allow_guest=True, methods=['POST'])
def handle_telegram_webhook():
    """Called by Telegram when someone messages the bot.

    Hardened 2026-11-30: before this, any message without text (a photo, a sticker) or a forged POST
    matched every already-linked account (their pairing code is blank) and moved one of them to the
    sender's chat. Now:
      - when site_config `telegram_webhook_secret` is set (and given to Telegram with setWebhook
        secret_token), requests without that X-Telegram-Bot-Api-Secret-Token header are refused;
      - only "/start <40-character code>" from a private chat links an account, and only a code made in
        the last 24 hours, once;
      - "/stop" unlinks that chat; anything else gets a short how-to reply and changes nothing.
    """
    secret = frappe.conf.get('telegram_webhook_secret')
    if secret:
        given = frappe.get_request_header('X-Telegram-Bot-Api-Secret-Token') or ''
        if not hmac.compare_digest(given, secret):
            frappe.local.response['http_status_code'] = 403
            return {'ok': False}

    data = frappe.request.get_json(silent=True) or {}
    message = data.get('message') or {}
    chat = message.get('chat') or {}
    chat_id = chat.get('id')
    if not chat_id or chat.get('type') != 'private':
        return {'ok': True}
    chat_id = str(chat_id)
    text = (message.get('text') or '').strip()

    match = PAIRING_MESSAGE.match(text)
    if match:
        tus = frappe.db.get_value(
            'Telegram User Settings', {'telegram_token': match.group(1)},
            ['name', 'telegram_settings', 'modified'], as_dict=True,
        )
        if tus and get_datetime(tus.modified) >= add_to_date(now_datetime(), hours=-PAIRING_CODE_HOURS):
            frappe.db.set_value('Telegram User Settings', tus.name, {
                'telegram_chat_id': chat_id,
                'telegram_token': '',
            })
            frappe.db.commit()
            _reply(_bot_token(tus.telegram_settings), chat_id,
                   'You are now linked. Your OE Manager alerts (tokens, payments, dues, visitors) will arrive here. '
                   'Send /stop at any time to unlink.')
        else:
            _reply(_bot_token(), chat_id,
                   'This link has expired or has already been used. Open the OE Manager app and choose '
                   '"Link Telegram" again.')
        return {'ok': True}

    if text.lower() == '/stop':
        linked = frappe.get_all('Telegram User Settings', filters={'telegram_chat_id': chat_id}, pluck='name')
        for name in linked:
            frappe.db.set_value('Telegram User Settings', name, 'telegram_chat_id', '')
        frappe.db.commit()
        _reply(_bot_token(), chat_id,
               'You have been unlinked and will get no more OE Manager alerts here.' if linked
               else 'This chat is not linked to an OE Manager account.')
        return {'ok': True}

    _reply(_bot_token(), chat_id,
           'To get your OE Manager alerts here, open the OE Manager app and choose "Link Telegram".')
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
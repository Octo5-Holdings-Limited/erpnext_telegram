# -*- coding: utf-8 -*-
from __future__ import unicode_literals
from . import __version__ as app_version

app_name = "erpnext_telegram_integration"
app_title = "Erpnext Telegram Integration"
app_publisher = "Damilare Abioye"
app_description = "Telegram Integration For Frappe - Erpnext"
app_icon = "octicon octicon-file-directory"
app_color = "grey"
app_email = "dare@dabioye.com"
app_license = "MIT"

app_include_js = "/assets/js/erpnext_telegram_integration.min.js"

# Document Events — cleaned up to remove duplicates and nonsensical hooks
doc_events = {
    "*": {
        "validate": [
            "erpnext_telegram_integration.erpnext_telegram_integration.doctype.telegram_notification.telegram_notification.run_telegram_notifications",
            "erpnext_telegram_integration.erpnext_telegram_integration.doctype.sms_notification.sms_notification.run_sms_notifications"
        ],
        "after_insert": [
            "erpnext_telegram_integration.erpnext_telegram_integration.doctype.telegram_notification.telegram_notification.run_telegram_notifications",
            "erpnext_telegram_integration.erpnext_telegram_integration.doctype.sms_notification.sms_notification.run_sms_notifications"
        ],
        "on_update": [
            "erpnext_telegram_integration.erpnext_telegram_integration.doctype.telegram_notification.telegram_notification.run_telegram_notifications",
            "erpnext_telegram_integration.erpnext_telegram_integration.doctype.sms_notification.sms_notification.run_sms_notifications"
        ],
        "on_submit": [
            "erpnext_telegram_integration.erpnext_telegram_integration.doctype.telegram_notification.telegram_notification.run_telegram_notifications",
            "erpnext_telegram_integration.erpnext_telegram_integration.doctype.sms_notification.sms_notification.run_sms_notifications"
        ],
        "on_cancel": [
            "erpnext_telegram_integration.erpnext_telegram_integration.doctype.telegram_notification.telegram_notification.run_telegram_notifications",
            "erpnext_telegram_integration.erpnext_telegram_integration.doctype.sms_notification.sms_notification.run_sms_notifications"
        ],
    }
}

# Scheduled Tasks
scheduler_events = {
    "daily": [
        "erpnext_telegram_integration.erpnext_telegram_integration.doctype.telegram_notification.telegram_notification.trigger_daily_alerts",
        "erpnext_telegram_integration.erpnext_telegram_integration.doctype.sms_notification.sms_notification.trigger_daily_alerts",
        "erpnext_telegram_integration.extra_notifications.doctype.date_notification.date_notification.trigger_daily_alerts",
    ],
}
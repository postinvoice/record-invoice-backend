import logging
from firebase_admin import messaging
from apps.account.models import FCMDeviceToken

logger = logging.getLogger(__name__)

def send_push_notification(user, title, body, data=None):
    """
    Sends a push notification to all FCM devices registered for a given user.
    """
    tokens = list(user.fcm_tokens.values_list("token", flat=True))
    
    if not tokens:
        logger.info(f"No FCM tokens found for user {user.id}")
        return False

    message = messaging.MulticastMessage(
        notification=messaging.Notification(
            title=title,
            body=body,
        ),
        data=data or {},
        tokens=tokens,
    )

    try:
        response = messaging.send_multicast(message)
        logger.info(f"Successfully sent {response.success_count} messages for user {user.id}")
        
        if response.failure_count > 0:
            responses = response.responses
            failed_tokens = []
            for idx, resp in enumerate(responses):
                if not resp.success:
                    # The order of responses corresponds to the order of tokens
                    failed_tokens.append(tokens[idx])
            
            if failed_tokens:
                logger.warning(f"Failed to send to {len(failed_tokens)} tokens, removing them.")
                FCMDeviceToken.objects.filter(token__in=failed_tokens).delete()
                
        return response.success_count > 0
    except Exception as e:
        logger.error(f"Error sending push notification to user {user.id}: {str(e)}")
        return False

from typing import List, Optional

from flask import g

from alerta.app import create_celery_app
from alerta.exceptions import InvalidAction, RejectException
from alerta.models.alert import Alert
from alerta.utils.api import process_action, process_status

celery = create_celery_app()


@celery.task
def action_alerts(alerts: List[str], action: str, text: str, timeout: Optional[int], login: str, customers: Optional[List[str]] = None) -> None:
    updated = []
    errors = []
    for alert_id in alerts:
        alert = Alert.find_by_id(alert_id, customers)
        if not alert:
            errors.append(f'alert {alert_id} not found')
            continue

        try:
            g.login = login
            previous_status = alert.status
            alert, new_action, new_text, new_timeout = process_action(alert, action, text, timeout)
            alert = alert.from_action(new_action, new_text, new_timeout)
        except RejectException as e:
            errors.append(str(e))
            continue
        except InvalidAction as e:
            errors.append(str(e))
            continue
        except Exception as e:
            errors.append(str(e))
            continue

        if previous_status != alert.status:
            try:
                alert, new_status, new_text = process_status(alert, alert.status, new_text)
                alert = alert.from_status(new_status, new_text, new_timeout)
            except RejectException as e:
                errors.append(str(e))
                continue
            except Exception as e:
                errors.append(str(e))
                continue

        updated.append(alert.id)

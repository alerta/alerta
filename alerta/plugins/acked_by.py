import logging

from flask import g

from alerta.plugins import PluginBase

LOG = logging.getLogger('alerta.plugins')


class AckedBy(PluginBase):
    """
    Add "acked-by" attribute to alerts with login id of the operator when
    an alert is acked and automatically watch the alert, and "ack-text" with
    the text given with the ack, which history entries can be pushed out by
    HISTORY_LIMIT. Unset both when the alert is un-acked or re-opened.
    Un-watching requires manual intervention.

    To display them in the alert summary add "acked-by" and "ack-text" to
    the list of alert attributes in the COLUMNS server setting.
    """

    def pre_receive(self, alert, **kwargs):
        return alert

    def post_receive(self, alert, **kwargs):
        return

    def status_change(self, alert, status, text, **kwargs):

        if status == 'open':
            alert.attributes['acked-by'] = None
            alert.attributes['ack-text'] = None
        return alert

    def take_action(self, alert, action, text, **kwargs):

        if action == 'ack' and g.login:
            watch = 'watch:' + g.login
            alert.tags.append(watch)
            alert.attributes['acked-by'] = g.login
        if action == 'ack':
            alert.attributes['ack-text'] = text or None
        if action == 'unack':
            alert.attributes['acked-by'] = None
            alert.attributes['ack-text'] = None
        return alert

    def delete(self, alert, **kwargs) -> bool:
        raise NotImplementedError

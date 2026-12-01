"""Ponto de extensão para calendários externos (Google Calendar, Outlook...).

Implemente uma subclasse de CalendarProvider e atribua a `provider` para que
cada agendamento criado/alterado/cancelado seja espelhado no calendário externo.
"""


class CalendarProvider:
    def on_created(self, appointment: dict) -> None:
        pass

    def on_updated(self, appointment: dict) -> None:
        pass

    def on_cancelled(self, appointment: dict) -> None:
        pass


provider: CalendarProvider = CalendarProvider()

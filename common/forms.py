from django import forms


class StyledFormMixin:
    """Добавляет CSS-классы оформления ко всем виджетам формы.

    Подключать первым в списке базовых классов: ``class MyForm(StyledFormMixin, forms.Form)``.
    """

    def __init__(self, *args, **kwargs):
        super().__init__(*args, **kwargs)
        for field in self.fields.values():
            widget = field.widget
            css = "check" if isinstance(widget, forms.CheckboxInput) else "control"
            widget.attrs["class"] = f'{widget.attrs.get("class", "")} {css}'.strip()

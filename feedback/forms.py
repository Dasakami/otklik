from django import forms
from django.db.models import Count, Q
from django.utils.text import slugify

from common.forms import StyledFormMixin
from common.text import name_taken

from . import services
from .models import Category, Comment, Suggestion

Status = Suggestion.Status


class SuggestionForm(StyledFormMixin, forms.ModelForm):
    class Meta:
        model = Suggestion
        fields = ["category", "title", "body", "is_anonymous"]
        widgets = {
            "title": forms.TextInput(attrs={"placeholder": "Коротко: что предлагаете?", "autocomplete": "off"}),
            "body": forms.Textarea(attrs={"rows": 7, "placeholder": "Опишите проблему и предлагаемое решение. Чем конкретнее, тем лучше."}),
        }

    def __init__(self, *args, user, **kwargs):
        super().__init__(*args, **kwargs)
        self.user = user
        self.fields["category"].queryset = Category.objects.filter(is_active=True)
        self.fields["category"].empty_label = "— выберите категорию —"

    def clean_title(self):
        title = " ".join(self.cleaned_data["title"].split())
        if len(title) < 10:
            raise forms.ValidationError("Заголовок слишком короткий — минимум 10 символов.")
        return title

    def clean_body(self):
        body = self.cleaned_data["body"].strip()
        if len(body) < 30:
            raise forms.ValidationError("Опишите предложение подробнее — минимум 30 символов.")
        if len(body) > 5000:
            raise forms.ValidationError("Слишком длинный текст — максимум 5000 символов.")
        return body

    def clean(self):
        cleaned = super().clean()
        errors = services.check_submission(
            self.user, cleaned.get("title"), instance=self.instance if self.instance.pk else None
        )
        for field, message in errors.items():
            self.add_error(None if field == "__all__" else field, message)
        return cleaned


class CommentForm(StyledFormMixin, forms.ModelForm):
    class Meta:
        model = Comment
        fields = ["body"]
        labels = {"body": "Ваш комментарий"}
        widgets = {"body": forms.Textarea(attrs={"rows": 3, "placeholder": "Поддержите идею, уточните или предложите вариант"})}

    def clean_body(self):
        body = self.cleaned_data["body"].strip()
        if len(body) < 2:
            raise forms.ValidationError("Комментарий пустой.")
        return body


class StatusForm(StyledFormMixin, forms.Form):
    status = forms.ChoiceField(label="Новый статус", choices=())
    note = forms.CharField(
        label="Ответ / причина", required=False, max_length=255,
        widget=forms.Textarea(attrs={"rows": 3, "placeholder": "Будет опубликован как официальный ответ (для отклонения — обязательно)"}),
    )  # fmt: skip

    expected_status = forms.CharField(widget=forms.HiddenInput, required=False)

    def __init__(self, *args, suggestion, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["expected_status"].initial = suggestion.status
        allowed = services.TRANSITIONS.get(suggestion.status, set())
        self.fields["status"].choices = [(v, label) for v, label in Status.choices if v in allowed]


class MergeForm(StyledFormMixin, forms.Form):
    original = forms.IntegerField(label="Номер исходного предложения", min_value=1,
                                  help_text="Дубль будет отклонён, его голоса перенесутся в исходное предложение.")  # fmt: skip


class CategoryForm(StyledFormMixin, forms.ModelForm):
    class Meta:
        model = Category
        fields = ["name", "icon", "description", "order", "is_active"]

    def clean_name(self):
        name = " ".join(self.cleaned_data["name"].split())
        others = Category.objects.exclude(pk=self.instance.pk) if self.instance.pk else Category.objects.all()
        if name_taken(others, "name", name):
            raise forms.ValidationError("Категория с таким названием уже есть.")
        return name

    def save(self, commit=True):
        if not self.instance.slug:
            base = slugify(self.cleaned_data["name"], allow_unicode=True) or "category"
            slug, n = base, 2
            while Category.objects.filter(slug=slug).exists():
                slug, n = f"{base}-{n}", n + 1
            self.instance.slug = slug
        return super().save(commit)


class FilterForm(StyledFormMixin, forms.Form):
    SORTS = [("popular", "Популярные"), ("new", "Новые"), ("discussed", "Обсуждаемые")]
    q = forms.CharField(label="Поиск", required=False, widget=forms.TextInput(attrs={"placeholder": "Слово из заголовка или текста"}))
    category = forms.ModelChoiceField(label="Категория", required=False, queryset=Category.objects.all(),
                                      to_field_name="slug", empty_label="Все категории")  # fmt: skip
    status = forms.ChoiceField(label="Статус", required=False)
    sort = forms.ChoiceField(label="Сортировка", required=False, choices=SORTS)

    def __init__(self, *args, statuses, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["status"].choices = [("", "Любой")] + [(v, Status(v).label) for v in statuses]

    def apply(self, qs):
        qs = qs.annotate(comments_total=Count("comments", distinct=True))
        if not self.is_valid():
            return qs.order_by("-votes_count", "-created_at")
        data = self.cleaned_data
        if term := (data.get("q") or "").strip():
            cond = Q()
            for v in {term, term.lower(), term.capitalize()}:
                cond |= Q(title__contains=v) | Q(body__contains=v)
            qs = qs.filter(cond)
        if data.get("category"):
            qs = qs.filter(category=data["category"])
        if data.get("status"):
            qs = qs.filter(status=data["status"])
        order = {"new": ["-created_at"], "discussed": ["-comments_total", "-created_at"]}.get(
            data.get("sort"), ["-votes_count", "-created_at"]
        )
        return qs.order_by(*order)

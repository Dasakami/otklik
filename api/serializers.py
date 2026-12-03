from rest_framework import serializers

from feedback import services
from feedback.models import Category, Comment, Suggestion


class CategorySerializer(serializers.ModelSerializer):
    class Meta:
        model = Category
        fields = ["id", "name", "slug", "icon", "description", "is_active"]


class SuggestionSerializer(serializers.ModelSerializer):
    category = serializers.SlugRelatedField(slug_field="slug", queryset=Category.objects.filter(is_active=True))
    author = serializers.CharField(source="author_display", read_only=True)
    has_voted = serializers.SerializerMethodField()

    class Meta:
        model = Suggestion
        fields = ["id", "title", "body", "category", "author", "is_anonymous", "status", "rejection_reason",
                  "votes_count", "has_voted", "created_at", "updated_at"]  # fmt: skip
        read_only_fields = ["status", "rejection_reason", "votes_count", "created_at", "updated_at"]

    def get_has_voted(self, obj):
        user = self.context["request"].user
        return user.is_authenticated and obj.votes.filter(user=user).exists()

    def validate_title(self, value):
        value = " ".join(value.split())
        if len(value) < 10:
            raise serializers.ValidationError("Минимум 10 символов.")
        return value

    def validate_body(self, value):
        if len(value.strip()) < 30:
            raise serializers.ValidationError("Минимум 30 символов.")
        return value.strip()

    def validate(self, attrs):
        errors = services.check_submission(self.context["request"].user, attrs.get("title"), instance=self.instance)
        if errors:
            raise serializers.ValidationError({("non_field_errors" if k == "__all__" else k): v for k, v in errors.items()})
        return attrs


class CommentSerializer(serializers.ModelSerializer):
    """Комментарий. Логин автора не отдаётся; у анонимного предложения автор скрыт так же, как на сайте."""

    author = serializers.SerializerMethodField()

    class Meta:
        model = Comment
        fields = ["id", "author", "body", "is_official", "is_hidden", "hidden_reason", "created_at"]
        read_only_fields = ["is_official", "is_hidden", "hidden_reason", "created_at"]

    def get_author(self, obj):
        request = self.context.get("request")
        return services.comment_author_display(obj, obj.suggestion, request.user if request else None)

    def to_representation(self, obj):
        data = super().to_representation(obj)
        request = self.context.get("request")
        if obj.is_hidden and not (request and services.is_moderator(request.user)):
            data["body"] = None
        return data


class StatusSerializer(serializers.Serializer):
    status = serializers.ChoiceField(choices=Suggestion.Status.choices)
    note = serializers.CharField(max_length=255, required=False, allow_blank=True)

from django import forms
from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.paginator import Paginator
from django.db.models import Count, Prefetch, Q
from django.http import JsonResponse
from django.shortcuts import get_object_or_404, redirect
from django.views.decorators.http import require_GET, require_http_methods, require_POST

from apps.accounts.views import account_page
from apps.anime.models import Anime
from apps.core.http import wants_json
from apps.core.query import contains_text

from .models import AnimeList, AnimeListItem


class ListForm(forms.ModelForm):
    class Meta:
        model = AnimeList
        fields = ["name", "description", "is_public"]
        widgets = {"description": forms.Textarea(attrs={"rows": 4})}


class AddAnimeForm(forms.Form):
    anime_list = forms.ModelChoiceField(queryset=AnimeList.objects.none(), label="Список")

    def __init__(self, user, *args, **kwargs):
        super().__init__(*args, **kwargs)
        self.fields["anime_list"].queryset = AnimeList.objects.filter(user=user)


def list_context(request):
    all_lists = AnimeList.objects.filter(user=request.user)
    q = request.GET.get("q", "").strip()[:100]
    visibility = request.GET.get("visibility", "")
    sort = request.GET.get("sort", "recent")
    qs = all_lists.annotate(item_count=Count("items"))
    if q:
        qs = qs.filter(contains_text(q, "name", "description"))
    if visibility in {"public", "private"}:
        qs = qs.filter(is_public=visibility == "public")
    preview_items = AnimeListItem.objects.select_related("anime").order_by("-created_at", "-pk")[:4]
    qs = qs.order_by({"recent": "-created_at", "name": "name", "updated": "-updated_at"}.get(sort, "-created_at"))
    qs = qs.prefetch_related(Prefetch("items", queryset=preview_items, to_attr="preview_items"))
    return {
        "page_obj": Paginator(qs, 9).get_page(request.GET.get("page")),
        "counts": all_lists.aggregate(
            total=Count("pk", distinct=True), items=Count("items"),
            public=Count("pk", distinct=True, filter=Q(is_public=True)),
            private=Count("pk", distinct=True, filter=Q(is_public=False)),
        ),
        "q": q, "visibility": visibility, "sort": sort,
    }


@login_required
@require_GET
def index(request):
    return account_page(request, "collections", title="Мои списки", nav="collections", create_form=ListForm(auto_id="new_%s"),
                        **list_context(request))


@require_GET
def detail(request, pk):
    visible = Q(is_public=True)
    if request.user.is_authenticated:
        visible |= Q(user=request.user)
    anime_list = get_object_or_404(AnimeList.objects.select_related("user").filter(visible), pk=pk)
    items = anime_list.items.select_related("anime").prefetch_related("anime__genres")
    return account_page(request, "collection_detail", title=anime_list.name, nav="collections", anime_list=anime_list,
                        owner=request.user.pk == anime_list.user_id,
                        page_obj=Paginator(items, 9).get_page(request.GET.get("page")))


@login_required
@require_http_methods(["GET", "HEAD", "POST"])
def edit(request, pk=None):
    anime_list = get_object_or_404(AnimeList, pk=pk, user=request.user) if pk else AnimeList(user=request.user)
    form = ListForm(request.POST if request.method == "POST" else None, instance=anime_list)
    if form.is_valid():
        anime_list = form.save()
        messages.success(request, "Список сохранён.")
        return redirect("collections:detail", pk=anime_list.pk)
    return account_page(request, "collections", title="Мои списки", nav="collections", form=form, anime_list=anime_list,
                        **list_context(request))


@login_required
@require_POST
def delete(request, pk):
    get_object_or_404(AnimeList, pk=pk, user=request.user).delete()
    messages.success(request, "Список удалён.")
    return redirect("collections:index")


@login_required
@require_http_methods(["GET", "HEAD", "POST"])
def add(request, slug):
    anime = get_object_or_404(Anime, slug=slug)
    form = AddAnimeForm(request.user, request.POST if request.method == "POST" else None)
    if form.is_valid():
        _, created = AnimeListItem.objects.get_or_create(anime_list=form.cleaned_data["anime_list"], anime=anime)
        if wants_json(request):
            return JsonResponse({"created": created})
        messages.success(request, "Аниме добавлено в список.")
        return redirect(anime)
    if form.is_bound and wants_json(request):
        return JsonResponse({"error": "Выберите один из своих списков."}, status=400)
    return account_page(request, "collection_add", title="Добавить в коллекцию", nav="collections", anime=anime, form=form)


@login_required
@require_POST
def remove(request, pk, item_pk):
    anime_list = get_object_or_404(AnimeList, pk=pk, user=request.user)
    get_object_or_404(AnimeListItem, pk=item_pk, anime_list=anime_list).delete()
    messages.success(request, "Аниме удалено из списка.")
    return redirect("collections:detail", pk=pk)

from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('anime', '0004_episode_sources'),
    ]

    operations = [
        migrations.AddField(
            model_name='anime',
            name='genre_order',
            field=models.CharField(blank=True, help_text='Коды жанров через запятую. Остальные жанры идут по алфавиту.', max_length=255, verbose_name='Порядок жанров на карточке'),
        ),
        migrations.AddField(
            model_name='genre',
            name='directory_order',
            field=models.PositiveSmallIntegerField(blank=True, default=100, help_text='Оставьте пустым для тегов, которые видны только у аниме и в поиске.', null=True, verbose_name='Порядок в каталоге жанров'),
        ),
        migrations.AddField(
            model_name='genre',
            name='english_title',
            field=models.CharField(blank=True, max_length=60, verbose_name='Название на английском'),
        ),
    ]

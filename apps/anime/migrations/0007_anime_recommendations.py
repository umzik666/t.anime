import django.db.models.deletion
from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('anime', '0006_catalog_assets'),
    ]

    operations = [
        migrations.CreateModel(
            name='AnimeRecommendation',
            fields=[
                ('id', models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
                ('position', models.PositiveSmallIntegerField(default=1, verbose_name='Порядок')),
                ('anime', models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name='recommendations', to='anime.anime')),
                ('target', models.ForeignKey(on_delete=django.db.models.deletion.CASCADE, related_name='recommended_for', to='anime.anime', verbose_name='Аниме')),
            ],
            options={
                'verbose_name': 'похожее аниме',
                'verbose_name_plural': 'Похожие аниме',
                'ordering': ('position', 'pk'),
                'constraints': [models.UniqueConstraint(fields=('anime', 'target'), name='unique_anime_recommendation'), models.CheckConstraint(condition=models.Q(('anime', models.F('target')), _negated=True), name='exclude_self_recommendation')],
            },
        ),
    ]

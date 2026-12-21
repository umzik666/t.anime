import django.core.validators
import django.db.models.deletion
from django.conf import settings
from django.db import migrations, models


class Migration(migrations.Migration):

    dependencies = [
        ('minigames', '0003_typed_answers'),
        migrations.swappable_dependency(settings.AUTH_USER_MODEL),
    ]

    operations = [
        migrations.AddField(
            model_name='gamerun',
            name='answer_seconds',
            field=models.PositiveSmallIntegerField(null=True),
        ),
        migrations.AddField(
            model_name='gamerun',
            name='guest_number',
            field=models.PositiveSmallIntegerField(null=True),
        ),
        migrations.AddField(
            model_name='gamerun',
            name='previous_place',
            field=models.PositiveSmallIntegerField(null=True),
        ),
        migrations.AddField(
            model_name='gamerun',
            name='replay_cost',
            field=models.PositiveIntegerField(default=0),
        ),
        migrations.AlterField(
            model_name='gamequestion',
            name='clip',
            field=models.FileField(blank=True, upload_to='quiz/', validators=[django.core.validators.FileExtensionValidator(['mp4', 'webm', 'mp3', 'ogg', 'm4a'])], verbose_name='фрагмент опенинга'),
        ),
        migrations.CreateModel(
            name='GameRoom',
            fields=[
                ('id', models.BigAutoField(auto_created=True, primary_key=True, serialize=False, verbose_name='ID')),
                ('code', models.CharField(max_length=6, unique=True)),
                ('created_at', models.DateTimeField(auto_now_add=True)),
                ('started_at', models.DateTimeField(null=True)),
                ('next_round_at', models.DateTimeField(null=True)),
                ('rematch', models.OneToOneField(null=True, on_delete=django.db.models.deletion.SET_NULL, related_name='+', to='minigames.gameroom')),
            ],
        ),
        migrations.AddField(
            model_name='gamerun',
            name='room',
            field=models.ForeignKey(null=True, on_delete=django.db.models.deletion.CASCADE, related_name='runs', to='minigames.gameroom'),
        ),
        migrations.AddConstraint(
            model_name='gamerun',
            constraint=models.UniqueConstraint(condition=models.Q(('abandoned', False)), fields=('room', 'owner_key'), name='unique_room_session'),
        ),
        migrations.AddConstraint(
            model_name='gamerun',
            constraint=models.UniqueConstraint(condition=models.Q(('abandoned', False)), fields=('room', 'user'), name='unique_room_user'),
        ),
    ]

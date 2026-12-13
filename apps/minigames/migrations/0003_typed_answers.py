from django.db import migrations, models


def copy_answers(apps, schema_editor):
    database = schema_editor.connection.alias
    questions = apps.get_model("minigames", "GameQuestion").objects.using(database)
    for question in questions.select_related("anime").iterator(chunk_size=2000):
        options = question.options
        index = question.correct_index
        answer = ""
        if isinstance(options, list) and index is not None and 0 <= index < len(options):
            choice = options[index]
            if isinstance(choice, str):
                answer = choice.strip()
        if not any(character.isalnum() for character in answer) and question.anime:
            answer = question.anime.title
        question.answer = answer[:200] if any(character.isalnum() for character in answer[:200]) else ""
        if not question.answer:
            question.active = False
        question.save(using=database, update_fields=["answer", "active"])

    runs = apps.get_model("minigames", "GameRun").objects.using(database)
    runs.filter(last_answer__gte=0).update(answer_correct=True)
    runs.filter(last_answer__lt=0).update(answer_correct=False)


class Migration(migrations.Migration):
    dependencies = [
        ("minigames", "0002_duelqueue_gamerun_abandoned_gameduel_gamerun_duel"),
    ]

    operations = [
        migrations.AddField(
            model_name="gamequestion",
            name="answer",
            field=models.CharField(default="", max_length=200, verbose_name="правильное название"),
            preserve_default=False,
        ),
        migrations.AddField(
            model_name="gamerun",
            name="answer_correct",
            field=models.BooleanField(null=True),
        ),
        # The previous answer lists cannot be reconstructed from one stored title.
        migrations.RunPython(copy_answers),
        migrations.RemoveField(model_name="gamequestion", name="options"),
        migrations.RemoveField(model_name="gamequestion", name="correct_index"),
        migrations.RemoveField(model_name="gamerun", name="last_answer"),
    ]

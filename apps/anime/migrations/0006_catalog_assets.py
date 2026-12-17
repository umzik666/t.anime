from django.db import migrations


IMAGES = {
    "8d15cdf051b5cec3.png": "orb.png",
    "f6d4d25d48c9e521.png": "delicious-in-dungeon.png",
    "3e26bbf9999387cf.png": "blue-box.png",
    "fac49e0768750246.png": "bocchi.png",
    "cbeffa654b99ab23.png": "kaiju-8.png",
    "98ef663bb7bddfa2.png": "frieren.png",
    "cf5555d84d881f25.png": "dandadan.png",
    "328217a1d0100391.png": "apothecary-diaries.png",
    "e93098ec0296797c.png": "solo-leveling.png",
    "ac9deb0cc3ada95d.png": "vinland-saga-2.png",
    "faf3bbaee7402372.png": "demon-slayer.jpeg",
    "be44ca48dcf98243.png": "demon-slayer-mugen-train.jpeg",
    "3eb60af16875563b.png": "demon-slayer-entertainment.jpeg",
    "a2ae1c885e1f1e50.png": "demon-slayer-swordsmith.jpeg",
    "782c753f02b94eab.png": "jujutsu-kaisen.jpeg",
    "301b96edf54a25a6.png": "fullmetal-alchemist.png",
    "24d15b173e773581.png": "steins-gate.png",
    "de80e3c39b843fdc.png": "gintama-the-final.png",
    "eeb404c4b6b60dc3.png": "hunter-x-hunter-2011.png",
    "b024b7039c368201.png": "action.png",
    "17695469172ce157.png": "demon-slayer-wide.png",
    "be3171522dd3c827.png": "chainsaw-man.jpeg",
    "4f85ec02f1a5ae63.png": "bleach.jpeg",
    "2b53f33d670f3754.png": "dororo.jpeg",
    "e85ff8ca18bdb7fc.png": "attack-on-titan.jpeg",
}


def update_paths(apps, schema_editor, *, reverse=False):
    fields = (
        ("Anime", "poster_asset"),
        ("Anime", "backdrop_asset"),
        ("Genre", "cover_asset"),
        ("Character", "portrait_asset"),
        ("Episode", "thumbnail_asset"),
    )
    for model, field in fields:
        rows = apps.get_model("anime", model).objects.using(schema_editor.connection.alias)
        for original, name in IMAGES.items():
            old, new = f"figma/{original}", f"images/anime/{name}"
            if reverse:
                old, new = new, old
            rows.filter(**{field: old}).update(**{field: new})


def restore_paths(apps, schema_editor):
    update_paths(apps, schema_editor, reverse=True)


class Migration(migrations.Migration):
    dependencies = [("anime", "0005_catalog_display")]
    operations = [migrations.RunPython(update_paths, restore_paths)]

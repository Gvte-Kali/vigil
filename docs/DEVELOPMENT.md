# Maintenir la documentation Vigil

GitHub Pages publie `main:/docs`. La vérification GitHub Actions compile le
site et contrôle le HTML généré. La publication continue d’utiliser GitHub
Pages. Just the Docs est fixé à `v0.12.0` dans `_config.yml`.

Depuis `docs/`, avec Ruby, Bundler et les outils de compilation natifs :

```bash
bundle install
bundle exec jekyll build --strict_front_matter
python3 ../scripts/docs/check_site.py _site
bundle exec jekyll serve
```

Ouvrir `http://127.0.0.1:4000/vigil/`. Pour tester un site à la racine d’un
domaine, compiler avec `--baseurl ''` et passer le même argument au contrôle.
Garder les sorties générées et les dépendances locales hors du dépôt.

## Ajouter une page ou une traduction

1. Créer le fichier sous `fr/` ou `en/`. Indiquer `layout: reference`,
   un `title` traduit, un `permalink` commençant par `/fr/` ou `/en/` et
   se terminant par `/`, et un `translation_key` unique par langue.
2. Donner le même `translation_key` à la traduction. Les URL et noms de
   fichiers peuvent différer. Pour une page sans traduction, le sélecteur
   renvoie vers l’accueil de la langue demandée et signale cette absence.
3. Définir éventuellement `parent` et `grand_parent` avec les titres
   de la langue active. Utiliser `nav_order` pour l’ordre des rubriques.
   Les pages sont recherchables par défaut. `nav_exclude: true` et
   `search_exclude: true` désactivent indépendamment les deux entrées.
4. Pointer les liens Markdown vers les fichiers sources, avec des liens
   relatifs. Pour les liens Liquid et les ressources communes, utiliser
   `relative_url`. Si une URL publiée change, conserver l’ancienne
   dans `redirect_from` sur la nouvelle page.
5. Compiler et lancer le contrôle avant publication. Le contrôle
   signale les traductions manquantes et bloque les liens cassés, les
   correspondances invalides et les mélanges de langues. Relire les
   traductions existantes après toute modification de fond.

Le layout `reference` conserve le menu et le fil d’Ariane de Just the Docs
avec un jeu de pages filtré par langue. Le filtre fait partie de la clé
de cache du menu. Chaque langue publie son index sous `search.json`,
construit par l’include commun `search-index.json`. Le moteur de recherche
du navigateur charge un seul index, puis classe et limite ses résultats.
Le thème Graphite reste partagé, de même que le logo Vigil.

## Recette sur le site publié

- Depuis `/vigil/`, ouvrir les deux cartes à la souris puis au clavier sur
  ordinateur et téléphone. Vérifier le retour au sélecteur et à l’accueil
  localisé.
- Ouvrir les pages antivirus dans les deux sens avec FR/EN. Vérifier le
  menu actif, le fil d’Ariane et les résultats de recherche.
- Ouvrir une ancienne URL en `.html` et une URL terminée par `/`. Vérifier
  la destination et la conservation du fragment lorsque JavaScript est actif.
- Ouvrir une URL inexistante sous chaque langue et vérifier le retour
  proposé. Consulter l’état du déploiement GitHub Pages après la fusion.

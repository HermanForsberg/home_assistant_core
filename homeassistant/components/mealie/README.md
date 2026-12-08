# Recipe Ranking Feature
This is the documentation for the recipe ranking feature in the Mealie extension.

Once a day, the feature fetches the grocery promotions of the stores near you from
[Matpriskollen](https://matpriskollen.se) and ranks your Mealie recipes by how many of
their ingredients are on sale. For every promoted ingredient it lists the stores that
have it on sale, nearest store first.

## Usage

### Requirements
- A Mealie server, version 3.2.0 or later, set up in the Mealie integration.
- A Swedish postal code. Matpriskollen only covers stores in Sweden.
- The [`aiomatpriskollen`](https://github.com/Oskmey/aiomatpriskollen) package. It is
  not on PyPI yet, so install it into the Home Assistant environment from a local clone:

  ```bash
  uv pip install -e /path/to/aiomatpriskollen
  ```

  or run this to install directly from GitHub:

    ```bash
    uv pip install --no-deps "git+https://github.com/Oskmey/aiomatpriskollen.git"
    ```

### Turn it on
1. Go to **Settings → Devices & services → Mealie → Configure**.
2. Enter your postal code and select **Submit**.
   - An invalid or unknown postal code shows an error, and nothing is saved.
   - Leave the field empty to turn the feature off again.

Saving reloads the integration and starts the first ranking in the background. After
that, promotions and rankings are refreshed every 24 hours. If Matpriskollen or Mealie
cannot be reached, the previous ranking is kept and the next scheduled refresh tries
again. The other Mealie entities are not affected.

### How recipes are ranked
- A recipe is recommended when at least one of its ingredients matches a promotion that
  is active today.
- Recipes with more promoted ingredients come first. Recipes with the same number are
  sorted by name.
- A food used several times in one recipe counts once.
- If nothing matches, the list is empty.


## For developers

| File | Responsibility |
|---|---|
| `coordinator.py` | `MealiePromotionsCoordinator`: daily fetch of stores, offers and recipes |
| `parser.py` | Sends texts to Mealie's ingredient parser (`api/parser/ingredients`) |
| `promotions.py` | Matches parsed offers with recipe foods and ranks the recipes |

Run the tests for the feature:

```bash
uv run --no-sync pytest tests/components/mealie/test_coordinator.py tests/components/mealie/test_promotions.py tests/components/mealie/test_parser.py
```

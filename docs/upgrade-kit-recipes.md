# Add a recipe to a Braumeister with touchscreen controller V2

Choose the local configuration entry for the touchscreen controller V2 and enable remote control on that controller. The Home Assistant action `speidel_braumeister.add_kit_recipe` accepts one recipe in the touchscreen editor's format. Homebrew-as-Code (HBAC) can build the same payload from a reviewed recipe.

```yaml
action: speidel_braumeister.add_kit_recipe
data:
  config_entry_id: YOUR_CONTROLLER_ENTRY_ID
  recipe:
    name: Wheat ale
    style: Weizen
    notes: ""
    brew:
      mashTemperature: 62
      rests: [{temperature: 62, duration: 30}]
      boilDuration: 60
      boils: []
      malts: []
      volume: 20
      secondWash: 0
      outputVolume: 18
      plato: 0
      waterName: ""
    additions: []
    fermentation: []
    maturation: []
response_variable: recipe_result
```

The controller assigns the recipe UUID. Home Assistant checks the existing list, saves the new draft once, reads back its contents, and compares the existing recipe entries before reporting success. Concurrent requests for the same controller share the device session lock. A lost save response triggers a read-back check.

| Result | Meaning |
|---|---|
| `confirmed` | The new recipe matches the submitted fields. The list grew by one and all previous entries match their original IDs, names, styles, dates, and revisions. |
| `already_exists` | The controller already has a recipe with this name. Name matching ignores case and surrounding spaces. |
| `rejected` | The controller rejected the save or another client owns the local session. |
| `outcome_unknown` | Home Assistant could not verify the outcome. Review the recipe list on the controller before submitting again. |

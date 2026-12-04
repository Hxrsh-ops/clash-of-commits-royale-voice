# Initial command contract

Voice converts spoken phrases into Command dataclasses; controller never parses text.

| Example | card | location |
| --- | --- | --- |
| Drop Valkyrie in the middle | valkyrie | middle |
| Fireball the right bridge | fireball | right_bridge |
| Hog left bridge | hog_rider | left_bridge |

Starter aliases live in data/card_aliases.json and data/location_aliases.json.
The mock producer directly creates structured commands. The actual speech parser
is a Member 1 TODO. Emergency pause is a controller/UI operation, not a card command.

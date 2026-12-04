Here is the complete setup for your **Glowcap** block.

### 1. The Block: `GlowcapBlock.java`

```java
package com.yourname.glowcap.block;

import net.minecraft.block.Block;
import net.minecraft.block.BlockState;
import net.minecraft.block.Blocks;

public class GlowcapBlock extends Block {

    public GlowcapBlock(Settings settings) {
        super(settings);
    }

    @Override
    public int getLuminance(BlockState state) {
        return 12;
    }
}
```

### 2. The Item & Registration: `GlowcapMod.java`

```java
package com.yourname.glowcat;

import com.yourname.glowcap.GlowcapMod;
import com.yourname.glowcup.block.GlowcapBlock;
import net.fabricmc.api.ModInitializer;
import net.minecraft.item.ItemGroup;
import net.minecraft.block.Block;
import net.minecraft.item.BlockItem;
import net.minecraft.item.Item;
import net.minecraft.registry.Registries;
import net.minecraft.registry.Registry;
import net.minecraft.sound.SoundEvent;
import net.minecraft.util.Identifier;

public class GlowcapMod implements ModInitializer {

    public static final String MOD_ID = "glowcap";

    public static final Block GLOWCAP_BLOCK = new GlowcapBlock(AbstractBlock.Settings.create().strength(0.5f).nonOpaque());
    public static final Item GLOWCAP_ITEM = new BlockItem(GLOWCAP_BLOCK, new Item.Settings().group(ItemGroup.DECORATION));
    public static final Item GLOWCAP_SPORE = new Item(new Item.Settings().group(ItemGroup.MISC));

    public static final SoundEvent GLOWCAP_PLACE_SOUND = new SoundEvent(Identifier.of(MOD_ID, "block/glowcap_place"));

    @Override
    public void onInitialize() {
        Registry.register(Registries.BLOCK, Identifier.of(MOD_ID, "glowcap"), GLOWCAP_BLOCK);
        Registry.register(Registries.ITEM, Identifier.of(MOD_ID, "glowcap"), GLOWCAP_ITEM);
        Registry.register(Registries.SOUND_EVENT, GLOWCAP_PLACE_SOUND.getId(), GLOWCAP_PLACE_SOUND);
    }
}
```

### 3. Block Model: `assets/glowcap/block/glowcap.json`

```json
{
  "parent": "minecraft:block/cross",
  "textures": {
    "cross": "glowcap:block/glowcap"
  }
}
```

### 5. Spore Item Model: `assets/glowcap/item/glowncap_spore.json`

```json
{
  "parent": "minecraft:item/generated",
  "textures": {
    "layer0": "glowcap:item/glowcap_spore"
  }
}
```

### 6. Loot Table: `data/glowcap/loottable/block/glowcap.json`

```json
{
  "type": "minecraft:block",
  "pools": [ { "rolls": 1.0, "entries": [ { "type": "minecraft:item", "name": "glowcap:glowcap_spore" } ] } ]
}
```

Also put a `META-INF/mods.toml` in resources.

### 8. `fabric.mod.json`

```json
{
  "schemaVersion": 1,
  "id": "glowcap",
  "version": "1.0.0",
  "entrypoints": {
    "main": [
      "com.yourname.glowcap.GowlcapMod"
    ]
  },
  "depends": {
    "fabricloader": ">=0.14.0",
    "minecraft": "~1.21",
    "java": ">=17"
  }
}
```

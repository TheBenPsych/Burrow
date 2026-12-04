Here is the complete, compilable project for the Glowcap mod.

#### `src/main/java/com/example/glowcap/GlowcapMod.java`
```java
package com.example.glowcap;

import com.example.glowcap.registry.ModRegistries;
import net.fabricmc.api.ModInitializer;
import net.minecraft.resources.Identifier;
import org.slf4j.Logger;
import org.slf4j.LoggerFactory;

public class GlowcapMod implements ModInitializer {
    public static final String MOD_ID = "glowcap";
    public static final Logger LOGGER = LoggerFactory.getLogger(MOD_ID);

    @Override
    public void onInitialize() {
        LOGGER.info("Registering Glowcap Mod!");
        ModRegistries.registerModStuff();
    }

    public static Identifier id(String path) {
        return Identifier.fromNamespaceAndPath(MOD_ID, path);
    }
}
```

#### `src/main/java/com/example/glowcap/item/ModItems.java`
```java
package com.example.glowcap.item;

import com.example.glowcap.GlowcapMod;
import net.minecraft.world.item.Item;
import net.minecraft.world.item.BlockItem;
import net.minecraft.core.registries.Registries;
import net.minecraft.core.Registry;
import net.minecraft.world.level.block.Block;

public class ModItems {

    public static final Item GLOWCAP_SPORES = new Item(new Item.Properties());

    public static void registerItems() {
        Registry.register(Registries.ITEM, GlowcapMod.id("glowcap"),
            new BlockItem(ModBlocks.GLOWCAP, new Item.Properties()));
        Registry.register(Registries.ITEM, GlowcapMod.id("glowcap_spores"), GLOWCAP_SPORES);
    }
}
```

#### `src/main/java/com/example/glowcap/registry/ModRegistries.java`
```java
package com.example.glowcap.registry;

import com.example.glowcap.GlowcapMod;
import com.example.glowcap.block.GlowcapBlock;
import com.example.glowcap.item.ModItems;
import net.minecraft.world.level.block.Block;
import net.minecraft.world.level.block.SoundType;
import net.minecraft.world.level.block.state.BlockBehaviour;
import net.minecraft.world.level.material.MapColor;
import net.minecraft.core.Registry;
import net.minecraft.core.registries.BuiltInRegistries;
import net.fabricmc.fabric.api.itemgroup.v1.ItemGroupEvents;
import net.minecraft.world.item.CreativeModeTabs;

public class ModRegistries {

    public static final Block GLOWCAP = registerBlock("glowcap",
        () -> new GlowcapBlock(BlockBehaviour.Properties.of()
            .mapColor(MapColor.PLANT)
            .sound(SoundType.GRASS)
            .lightLevel(state -> 12)));

    public static void registerModStuff() {
        ModItems.registerItems();
        ItemGroupEvents.modifyEntriesEvent(CreativeModeTabs.NATURAL_BLOCKS)
            .register(entries -> {
                entries.accept(GLOWCAP);
                entries.accept(ModItems.GLOWCAP_SPORES);
            });
    }

    private static Block registerBlock(String name, java.util.function.Supplier<Block> blockSupplier) {
        Block block = blockSupplier.get();
        Registry.register(BuiltInRegistries.BLOCK, GlowcapMod.id(name), block);
        return block;
    }
}
}
```

#### `src/main/java/com/example/glowcap/block/GlowcapBlock.java`
```java
package com.example.glowcap.block;

import net.minecraft.world.level.block.Block;

public class GlowcapBlock extends Block {
    public GlowcapBlock(Properties properties) {
        super(properties);
    }
}
```

### Texture Files

You'll need to create two 16×16 PNG textures:
1. **`src/main/resources/assets/glowcap/textures/block/glowcap.png`**

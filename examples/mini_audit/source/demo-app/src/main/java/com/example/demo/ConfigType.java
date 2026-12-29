package com.example.demo;

import java.util.Set;
import com.google.common.collect.Sets;

public enum ConfigType {
    Color("颜色", "color", (short) 1),
    Shape("形状", "shape", (short) 2);

    private final String name;
    private final String label;
    private final short type;

    public static Set<ConfigType> ALL_COLORS = Sets.newHashSet(ConfigType.Color);
    public static Set<ConfigType> ALL_SHAPES = Sets.newHashSet(ConfigType.Shape);

    ConfigType(String name, String label, short type) {
        this.name = name;
        this.label = label;
        this.type = type;
    }

    public String getName() {
        return name;
    }

    public short getType() {
        return type;
    }
}

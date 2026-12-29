package com.example.demo;

import java.util.Arrays;
import java.util.List;

public enum SubConfigType {
    Color_Red(ConfigType.Color, "红色", "red", 100101),
    Color_Green(ConfigType.Color, "绿色", "green", 100102),
    Color_Blue(ConfigType.Color, "蓝色", "blue", 100103),
    Shape_Circle(ConfigType.Shape, "圆形", "circle", 100201),
    Shape_Square(ConfigType.Shape, "方形", "square", 100202);

    private final ConfigType parent;
    private final String name;
    private final String label;
    private final int code;

    SubConfigType(ConfigType parent, String name, String label, int code) {
        this.parent = parent;
        this.name = name;
        this.label = label;
        this.code = code;
    }

    public ConfigType getParent() {
        return parent;
    }

    public String getName() {
        return name;
    }

    public int getCode() {
        return code;
    }

    public static List<SubConfigType> defaults() {
        return Arrays.asList(Color_Red, Color_Green, Color_Blue);
    }
}

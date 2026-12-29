package com.example.demo;

import java.util.List;

public class OtherLabelRegistry {

    private final List<SubConfigType> colorLabels = SubConfigType.defaults();

    public List<SubConfigType> getColorLabels() {
        return colorLabels;
    }
}

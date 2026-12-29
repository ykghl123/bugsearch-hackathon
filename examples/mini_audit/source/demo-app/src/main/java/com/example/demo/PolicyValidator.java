package com.example.demo;

import java.util.Arrays;
import java.util.List;

public class PolicyValidator {

    private static final List<SubConfigType> requiredColors = Arrays.asList(
            SubConfigType.Color_Red, SubConfigType.Color_Green, SubConfigType.Color_Blue);

    public List<SubConfigType> checkRequiredColors() {
        return requiredColors.subList(0, 2);
    }
}

package com.safede.mobile.ui.theme

import androidx.compose.foundation.isSystemInDarkTheme
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.darkColorScheme
import androidx.compose.material3.lightColorScheme
import androidx.compose.runtime.Composable
import androidx.compose.ui.graphics.Color

val SafeDEBlue = Color(0xFF2563EB)
val SafeDETeal = Color(0xFF0D9488)
val SafeDETealLight = Color(0xFF2DD4BF)
val SafeDEDanger = Color(0xFFDC2626)
val SafeDESuccess = Color(0xFF10B981)
val SafeDEWarning = Color(0xFFF59E0B)

private val DarkColors = darkColorScheme(
    primary = SafeDEBlue,
    onPrimary = Color.White,
    secondary = SafeDETealLight,
    onSecondary = Color(0xFF06201D),
    background = Color(0xFF0B1220),
    onBackground = Color(0xFFE2E8F0),
    surface = Color(0xFF131E33),
    onSurface = Color(0xFFF1F5F9),
    surfaceVariant = Color(0xFF1E293B),
    onSurfaceVariant = Color(0xFF94A3B8),
    error = Color(0xFFEF4444)
)

private val LightColors = lightColorScheme(
    primary = SafeDEBlue,
    onPrimary = Color.White,
    secondary = SafeDETeal,
    onSecondary = Color.White,
    background = Color(0xFFF1F5F9),
    onBackground = Color(0xFF0F172A),
    surface = Color.White,
    onSurface = Color(0xFF0F172A),
    surfaceVariant = Color(0xFFE2E8F0),
    onSurfaceVariant = Color(0xFF475569),
    error = SafeDEDanger
)

@Composable
fun SafeDETheme(
    darkTheme: Boolean = isSystemInDarkTheme(),
    content: @Composable () -> Unit
) {
    MaterialTheme(
        colorScheme = if (darkTheme) DarkColors else LightColors,
        content = content
    )
}

package com.darkkaiser.jeonnamedumap.ui.detail

import androidx.compose.material.icons.Icons
import androidx.compose.material.icons.automirrored.outlined.MenuBook
import androidx.compose.material.icons.outlined.Category
import androidx.compose.material.icons.outlined.Checkroom
import androidx.compose.material.icons.outlined.Devices
import androidx.compose.material.icons.outlined.DirectionsBus
import androidx.compose.material.icons.outlined.FitnessCenter
import androidx.compose.material.icons.outlined.Hotel
import androidx.compose.material.icons.outlined.MusicNote
import androidx.compose.material.icons.outlined.Palette
import androidx.compose.material.icons.outlined.Park
import androidx.compose.material.icons.outlined.Psychology
import androidx.compose.material.icons.outlined.SportsSoccer
import androidx.compose.material.icons.outlined.Visibility
import androidx.compose.ui.graphics.vector.ImageVector
import com.darkkaiser.jeonnamedumap.domain.model.StoreCategory

val StoreCategory.icon: ImageVector
    get() = when (this) {
        StoreCategory.EDUCATION -> Icons.AutoMirrored.Outlined.MenuBook
        StoreCategory.CAREER_APTITUDE -> Icons.Outlined.Psychology
        StoreCategory.ARTS_EXPERIENCE -> Icons.Outlined.Palette
        StoreCategory.OUTDOOR_EXPERIENCE -> Icons.Outlined.Park
        StoreCategory.SPORTS_ACTIVITY -> Icons.Outlined.FitnessCenter
        StoreCategory.SPORTS_GOODS -> Icons.Outlined.SportsSoccer
        StoreCategory.MUSICAL_INSTRUMENT -> Icons.Outlined.MusicNote
        StoreCategory.KIDS_APPAREL -> Icons.Outlined.Checkroom
        StoreCategory.OPTICAL -> Icons.Outlined.Visibility
        StoreCategory.IT_DEVICES -> Icons.Outlined.Devices
        StoreCategory.ACCOMMODATION -> Icons.Outlined.Hotel
        StoreCategory.TRANSPORTATION -> Icons.Outlined.DirectionsBus
        StoreCategory.OTHER -> Icons.Outlined.Category
    }

package com.darkkaiser.jeonnamedumap.ui.splash

import androidx.compose.animation.core.animateFloatAsState
import androidx.compose.animation.core.tween
import androidx.compose.foundation.BorderStroke
import androidx.compose.foundation.Image
import androidx.compose.foundation.background
import androidx.compose.foundation.layout.Arrangement
import androidx.compose.foundation.layout.Box
import androidx.compose.foundation.layout.BoxWithConstraints
import androidx.compose.foundation.layout.Column
import androidx.compose.foundation.layout.Row
import androidx.compose.foundation.layout.Spacer
import androidx.compose.foundation.layout.fillMaxSize
import androidx.compose.foundation.layout.fillMaxWidth
import androidx.compose.foundation.layout.height
import androidx.compose.foundation.layout.heightIn
import androidx.compose.foundation.layout.navigationBarsPadding
import androidx.compose.foundation.layout.padding
import androidx.compose.foundation.layout.size
import androidx.compose.foundation.layout.statusBarsPadding
import androidx.compose.foundation.rememberScrollState
import androidx.compose.foundation.shape.RoundedCornerShape
import androidx.compose.foundation.verticalScroll
import androidx.compose.material3.LinearProgressIndicator
import androidx.compose.material3.MaterialTheme
import androidx.compose.material3.Surface
import androidx.compose.material3.Text
import androidx.compose.runtime.Composable
import androidx.compose.runtime.getValue
import androidx.compose.ui.Alignment
import androidx.compose.ui.Modifier
import androidx.compose.ui.draw.clip
import androidx.compose.ui.graphics.Brush
import androidx.compose.ui.graphics.Color
import androidx.compose.ui.graphics.StrokeCap
import androidx.compose.ui.layout.ContentScale
import androidx.compose.ui.res.painterResource
import androidx.compose.ui.text.font.FontWeight
import androidx.compose.ui.text.style.TextAlign
import androidx.compose.ui.unit.dp
import androidx.compose.ui.unit.sp
import com.darkkaiser.jeonnamedumap.BuildConfig
import com.darkkaiser.jeonnamedumap.R
import androidx.lifecycle.compose.collectAsStateWithLifecycle
import com.darkkaiser.jeonnamedumap.data.sync.SyncProgress
import kotlinx.coroutines.flow.StateFlow
import com.darkkaiser.jeonnamedumap.ui.theme.BrandHeaderGradientColors
import com.darkkaiser.jeonnamedumap.ui.theme.BrandMintHighlight
import kotlin.math.roundToInt

/**
 * 앱 실행 시 브랜드 로고와 서버 사용처 데이터 다운로드 진행률을 표시하는 스플래시 화면.
 */
@Composable
fun SplashScreen(
    syncProgressFlow: StateFlow<SyncProgress>,
    modifier: Modifier = Modifier,
) {
    val syncProgress by syncProgressFlow.collectAsStateWithLifecycle()
    val animatedProgress by animateFloatAsState(
        targetValue = syncProgress.progress.coerceIn(0f, 1f),
        animationSpec = tween(durationMillis = 220),
        label = "splash_sync_progress",
    )
    val percentText = if (syncProgress.isIndeterminate) {
        "다운로드 중"
    } else {
        "${(animatedProgress * 100f).roundToInt().coerceIn(0, 100)}%"
    }

    val backgroundBrush = Brush.linearGradient(colors = BrandHeaderGradientColors)

    BoxWithConstraints(
        modifier = modifier
            .fillMaxSize()
            .background(backgroundBrush)
            .statusBarsPadding()
            .navigationBarsPadding(),
    ) {
        val minContentHeight = maxHeight
        Column(
            modifier = Modifier
                .fillMaxWidth()
                .heightIn(min = minContentHeight)
                .verticalScroll(rememberScrollState())
                .padding(horizontal = 28.dp, vertical = 24.dp),
            horizontalAlignment = Alignment.CenterHorizontally,
            verticalArrangement = Arrangement.SpaceBetween,
        ) {
            // 중앙 로고 및 서비스 타이틀
            Column(
                modifier = Modifier
                    .fillMaxWidth()
                    .padding(top = 24.dp, bottom = 28.dp),
                horizontalAlignment = Alignment.CenterHorizontally,
            ) {
                AppBrandLogo(sizeDp = 112)

                Spacer(modifier = Modifier.height(22.dp))

                Text(
                    text = "전남학생교육수당 사용처",
                    style = MaterialTheme.typography.headlineSmall,
                    color = Color.White,
                    textAlign = TextAlign.Center,
                )

                Spacer(modifier = Modifier.height(6.dp))

                Text(
                    text = "전남 꿈 실현 공생카드 지도·검색",
                    style = MaterialTheme.typography.bodyLarge,
                    color = Color.White.copy(alpha = 0.88f),
                    textAlign = TextAlign.Center,
                )
            }

            // 하단 데이터 동기화 진행률 카드 + 출처 표기
            Column(
                modifier = Modifier.fillMaxWidth(),
                horizontalAlignment = Alignment.CenterHorizontally,
            ) {
                Surface(
                    shape = RoundedCornerShape(18.dp),
                    color = Color.White.copy(alpha = 0.16f),
                    border = BorderStroke(1.dp, Color.White.copy(alpha = 0.24f)),
                    modifier = Modifier.fillMaxWidth(),
                ) {
                    Column(
                        modifier = Modifier
                            .fillMaxWidth()
                            .padding(horizontal = 18.dp, vertical = 16.dp),
                    ) {
                        Row(
                            modifier = Modifier.fillMaxWidth(),
                            horizontalArrangement = Arrangement.SpaceBetween,
                            verticalAlignment = Alignment.CenterVertically,
                        ) {
                            Text(
                                text = syncProgress.message,
                                style = MaterialTheme.typography.labelMedium,
                                color = Color.White,
                                fontWeight = FontWeight.Medium,
                                modifier = Modifier
                                    .weight(1f)
                                    .padding(end = 10.dp),
                            )
                            Text(
                                text = percentText,
                                style = MaterialTheme.typography.labelMedium,
                                color = BrandMintHighlight,
                                fontWeight = FontWeight.Bold,
                            )
                        }

                        Spacer(modifier = Modifier.height(10.dp))

                        if (syncProgress.isIndeterminate) {
                            LinearProgressIndicator(
                                modifier = Modifier
                                    .fillMaxWidth()
                                    .height(8.dp)
                                    .clip(RoundedCornerShape(999.dp)),
                                color = Color.White,
                                trackColor = Color.White.copy(alpha = 0.26f),
                                strokeCap = StrokeCap.Round,
                            )
                        } else {
                            LinearProgressIndicator(
                                progress = { animatedProgress },
                                modifier = Modifier
                                    .fillMaxWidth()
                                    .height(8.dp)
                                    .clip(RoundedCornerShape(999.dp)),
                                color = Color.White,
                                trackColor = Color.White.copy(alpha = 0.26f),
                                strokeCap = StrokeCap.Round,
                            )
                        }
                    }
                }

                Spacer(modifier = Modifier.height(16.dp))

                Text(
                    text = "전남 꿈 실현 공생카드 사용처 안내 · v${BuildConfig.VERSION_NAME}",
                    style = MaterialTheme.typography.labelSmall,
                    color = Color.White.copy(alpha = 0.72f),
                    textAlign = TextAlign.Center,
                )
            }
        }
    }
}

/**
 * 앱 런처 아이콘의 배경·전경 벡터를 결합해 스플래시·메뉴·앱 정보에서 공용으로 사용하는 브랜드 로고.
 */
@Composable
fun AppBrandLogo(
    sizeDp: Int,
    modifier: Modifier = Modifier,
) {
    val cornerRadius = (sizeDp * 0.25f).dp
    Surface(
        modifier = modifier.size(sizeDp.dp),
        shape = RoundedCornerShape(cornerRadius),
        shadowElevation = 10.dp,
        border = BorderStroke(1.5.dp, Color.White.copy(alpha = 0.45f)),
        color = Color.Transparent,
    ) {
        Box(modifier = Modifier.fillMaxSize()) {
            Image(
                painter = painterResource(id = R.drawable.ic_launcher_background),
                contentDescription = null,
                contentScale = ContentScale.Crop,
                modifier = Modifier.fillMaxSize(),
            )
            Image(
                painter = painterResource(id = R.drawable.ic_launcher_foreground),
                contentDescription = "전남학생교육수당 사용처 앱 로고",
                contentScale = ContentScale.Crop,
                modifier = Modifier.fillMaxSize(),
            )
        }
    }
}

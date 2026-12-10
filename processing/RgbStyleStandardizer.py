# -*- coding: utf-8 -*-

from qgis.core import (
    QgsProcessing,
    QgsProcessingException,
    QgsProcessingParameterBoolean,
    QgsProcessingParameterMultipleLayers,
    QgsProcessingParameterNumber,
    QgsProcessingParameterRasterLayer,
)

from ..core.config.LogUtils import LogUtils
from ..i18n.TranslationManager import STR
from ..utils.ToolKeys import ToolKey
from ..utils.raster.RasterLayerMetrics import RasterLayerMetrics
from ..utils.raster.RasterLayerRendering import RasterLayerRendering
from .BaseProcessingAlgorithm import BaseProcessingAlgorithm


class RgbStyleStandardizer(BaseProcessingAlgorithm):
    """
    QgsProcessingAlgorithm: Aplica padronizacao de estilo por percentil
    em um ou mais rasters RGB multibanda. Calcula os percentis das 3 primeiras
    bandas, ignora pixels transparentes quando houver mascara alfa, gera estilo
    QML sidecar e aplica o estilo em cada camada.
    """

    TOOL_KEY = ToolKey.RGB_STYLE_STANDARDIZER
    ALGORITHM_DISPLAY_NAME = STR.RGB_STYLE_STANDARDIZER_TITLE
    ALGORITHM_GROUP = BaseProcessingAlgorithm.GROUP_RASTER
    logger = LogUtils(tool=TOOL_KEY, class_name="RgbStyleStandardizer", level="DEBUG")

    INPUT_RASTER = "INPUT_RASTER"
    INPUT_RASTERS = "INPUT_RASTERS"
    LOWER_PCT = "LOWER_PCT"
    UPPER_PCT = "UPPER_PCT"
    DISPLAY_HELP = BaseProcessingAlgorithm.PARAM_DISPLAY_HELP

    def initAlgorithm(self, config=None):
        self.logger.debug("Inicializando algoritmo RgbStyleStandardizer...")
        self.load_preferences()

        input_raster = QgsProcessingParameterRasterLayer(
            self.INPUT_RASTER,
            STR.INPUT_RASTER_RGB,
        )
        input_raster.setHelp(STR.RGB_STYLE_INPUT_DESC)
        self.addParameter(input_raster)

        input_rasters = QgsProcessingParameterMultipleLayers(
            self.INPUT_RASTERS,
            STR.INPUT_RASTERS_RGB,
            QgsProcessing.TypeRaster,
            optional=True,
        )
        input_rasters.setHelp(STR.RGB_STYLE_INPUTS_DESC)
        self.addParameter(input_rasters)

        lower_pct = QgsProcessingParameterNumber(
            self.LOWER_PCT,
            STR.LOWER_PERCENTILE,
            type=QgsProcessingParameterNumber.Double,
            defaultValue=self.prefs.get("lower_pct", 2.0),
            minValue=0.0,
            maxValue=50.0,
        )
        lower_pct.setHelp(STR.LOWER_PERCENTILE_DESC)
        self.addParameter(lower_pct)

        upper_pct = QgsProcessingParameterNumber(
            self.UPPER_PCT,
            STR.UPPER_PERCENTILE,
            type=QgsProcessingParameterNumber.Double,
            defaultValue=self.prefs.get("upper_pct", 98.0),
            minValue=50.0,
            maxValue=100.0,
        )
        upper_pct.setHelp(STR.UPPER_PERCENTILE_DESC)
        self.addParameter(upper_pct)

        display_help = QgsProcessingParameterBoolean(
            self.DISPLAY_HELP,
            self.PARAM_DISPLAY_HELP_LABEL,
            defaultValue=self.prefs.get("display_help", True),
        )
        display_help.setHelp(STR.DISPLAY_HELP_DESC)
        self.addParameter(display_help)

    def processAlgorithm(self, params, context, feedback):
        self.logger.debug("Iniciando processAlgorithm do RgbStyleStandardizer...")

        try:
            selected_rasters = self.parameterAsLayerList(
                params,
                self.INPUT_RASTERS,
                context,
            ) or []
            selected_rasters = [
                raster for raster in selected_rasters if raster and raster.isValid()
            ]
            current_raster = self.parameterAsRasterLayer(
                params,
                self.INPUT_RASTER,
                context,
            )

            if selected_rasters:
                rasters = selected_rasters
                input_message = STR.RGB_INPUT_BATCH.format(count=len(rasters))
            elif current_raster and current_raster.isValid():
                rasters = [current_raster]
                input_message = STR.RGB_INPUT_CURRENT
            else:
                raise QgsProcessingException(STR.RGB_NO_VALID_INPUTS)

            lower_pct = self.parameterAsDouble(params, self.LOWER_PCT, context)
            upper_pct = self.parameterAsDouble(params, self.UPPER_PCT, context)
            display_help = self.parameterAsBool(params, self.DISPLAY_HELP, context)

            # --- Banner inicial ---
            self._push_banner(feedback, "PADRONIZADOR DE ESTILO RGB - CADMUS")
            self._push_info_line(feedback, "Percentis", f"{lower_pct}% - {upper_pct}%")
            if feedback:
                feedback.pushInfo(
                    STR.RGB_BATCH_STARTED.format(count=len(rasters))
                )
                feedback.pushInfo(input_message)
            if feedback:
                feedback.pushInfo("")

            success_count = 0
            failed_count = 0
            total = len(rasters)

            for index, raster in enumerate(rasters, start=1):
                if feedback and feedback.isCanceled():
                    break

                raster_name = raster.name() or raster.source()
                if feedback:
                    feedback.pushInfo(
                        STR.RGB_BATCH_ITEM.format(
                            current=index,
                            total=total,
                            name=raster_name,
                        )
                    )

                try:
                    result = self._process_raster(
                        raster=raster,
                        lower_pct=lower_pct,
                        upper_pct=upper_pct,
                        feedback=feedback,
                    )
                    success_count += 1
                    self.logger.debug(
                        f"Resultado do processamento: {result}",
                        raster=raster.source(),
                    )
                    if feedback:
                        feedback.pushInfo(
                            STR.RGB_BATCH_ITEM_SUCCESS.format(name=raster_name)
                        )
                except Exception as exc:
                    failed_count += 1
                    self.logger.exception(
                        exc,
                        code="RGB_STYLE_ITEM_ERROR",
                        raster=raster.source(),
                    )
                    if feedback:
                        feedback.reportError(
                            STR.RGB_BATCH_ITEM_ERROR.format(
                                name=raster_name,
                                error=exc,
                            )
                        )

                if feedback:
                    feedback.setProgress(int(index * 100 / total))

            if success_count == 0:
                raise QgsProcessingException(STR.RGB_BATCH_ALL_FAILED)

            # --- Salvar preferencias ---
            self.prefs.update({
                "lower_pct": lower_pct,
                "upper_pct": upper_pct,
                "display_help": display_help,
            })
            self.save_preferences()

            if feedback:
                feedback.pushInfo(
                    STR.RGB_BATCH_SUMMARY.format(
                        success=success_count,
                        failed=failed_count,
                    )
                )
            return {}

        except QgsProcessingException as e:
            self.logger.error(f"Erro de processamento: {e}")
            raise
        except ImportError as e:
            msg = f"Biblioteca necessaria nao disponivel: {e}"
            self.logger.error(msg)
            raise QgsProcessingException(msg)
        except Exception as e:
            msg = f"Erro nao tratado em processAlgorithm: {e}"
            self.logger.exception(e, code="RGB_STYLE_PROCESS_ERROR")
            raise QgsProcessingException(msg)

    def _process_raster(self, raster, lower_pct, upper_pct, feedback):
        """Aplica o estilo percentil a uma camada raster individual."""
        band_count = raster.bandCount()
        if band_count < 3:
            raise QgsProcessingException(
                STR.RGB_INSUFFICIENT_BANDS.format(
                    name=raster.name() or raster.source(),
                    count=band_count,
                )
            )

        raster_path = raster.source()
        alpha_band = RasterLayerMetrics.detect_alpha_band(
            raster_path,
            tool_key=self.TOOL_KEY,
        )
        if alpha_band is not None and feedback:
            feedback.pushInfo(
                STR.RGB_ALPHA_MASK_APPLIED.format(band=alpha_band)
            )

        return RasterLayerRendering.generate_percentil_multiband_style(
            raster_path=raster_path,
            band_indices=[1, 2, 3],
            lower_pct=lower_pct,
            upper_pct=upper_pct,
            alpha_band=alpha_band if alpha_band is not None else -1,
            valid_mask_band=alpha_band,
            opacity=1.0,
            algorithm="StretchToMinimumMaximum",
            layer=raster,
            feedback=feedback,
            tool_key=self.TOOL_KEY,
        )

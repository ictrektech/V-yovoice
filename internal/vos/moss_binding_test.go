package vos

import (
	"net/http/httptest"
	"testing"
)

func TestMossBindingLimitsAndExecutorPreflight(t *testing.T) {
	server, base := bindingFixture(t)
	limits := map[string]float64{"duration_seconds": 3600, "sample_rate": 16000, "hotwords_characters": 0, "input_bytes": 3600*32000 + 44}
	for _, key := range []string{"audiocpp-moss-transcribe-diarize-q8", "moss-transcribe-diarize-q8"} {
		t.Run(key, func(t *testing.T) {
			config := base
			config.Models = map[string]string{key: "voice.infer"}
			config.GatewayExecutors = nil
			config.InputLimitsVersion = 1
			config.ModelLimits = map[string]map[string]float64{key: limits}
			if err := validateBinding(config); err != nil {
				t.Fatalf("合法 MOSS 校准被拒绝：%v", err)
			}
			req := httptest.NewRequest("POST", "/api/v1/scheduler/binding", nil)
			if err := server.verifyBinding(req, config); err != nil {
				t.Fatalf("model.infer 执行器预检失败：%v", err)
			}
			// 缺少任一校准字段即拒绝。
			for missing := range limits {
				partial := map[string]float64{}
				for k, v := range limits {
					if k != missing {
						partial[k] = v
					}
				}
				config.ModelLimits = map[string]map[string]float64{key: partial}
				if err := validateBinding(config); err == nil {
					t.Fatalf("缺少 %s 未被拒绝", missing)
				}
			}
		})
	}
}

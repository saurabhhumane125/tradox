"use client";
import { useQuery } from "@tanstack/react-query";
import { api, endpoints } from "@/lib/api";
import { Prediction } from "@/types/prediction";

export function usePrediction(symbol: string, timeframe: string) {
  return useQuery<Prediction>({
    queryKey: ["prediction", symbol, timeframe],
    queryFn: async () => {
      const { data } = await api.get(
        endpoints.prediction(symbol, timeframe)
      );
      return data;
    },
    refetchInterval: 30000,
    staleTime: 15000,
  });
}
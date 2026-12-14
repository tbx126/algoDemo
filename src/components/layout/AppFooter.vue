<template>
  <footer class="mt-16 border-t border-gray-100 py-8 text-sm text-gray-500 dark:border-gray-800">
    <div class="container-page flex flex-col items-start justify-between gap-3 sm:flex-row sm:items-center">
      <div class="flex items-center gap-2">
        <img src="/logo.png" alt="" class="size-5 rounded object-contain opacity-90" />
        <span>总部算法平台 · 统一的算法与数据集评测平台</span>
      </div>
      <div class="flex flex-wrap gap-x-5 gap-y-1">
        <RouterLink to="/algorithms" class="hover:text-gray-900 dark:hover:text-white">算法</RouterLink>
        <RouterLink to="/datasets" class="hover:text-gray-900 dark:hover:text-white">数据集</RouterLink>
        <RouterLink to="/evals" class="hover:text-gray-900 dark:hover:text-white">评测中心</RouterLink>
        <span class="text-gray-400">评测中心为演示数据 · 双盒评测为本机实测</span>
      </div>
    </div>
  </footer>
</template>

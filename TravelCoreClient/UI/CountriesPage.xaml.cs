using System;
using System.Collections.Generic;
using System.Text;
using System.Windows;
using System.Windows.Controls;
using System.Windows.Data;
using System.Windows.Documents;
using System.Windows.Input;
using System.Windows.Media;
using System.Windows.Media.Imaging;
using System.Windows.Navigation;
using System.Windows.Shapes;
using TravelCoreClient.Models;
using TravelCoreClient.Services;

namespace TravelCoreClient
{
    public partial class CountriesPage : Page
    {
        public CountriesPage()
        {
            InitializeComponent();
        }

        private async void Page_Loaded(object sender, RoutedEventArgs e)
        {
            await LoadAsync();
        }

        private async void RefreshButton_Click(object sender, RoutedEventArgs e)
        {
            await LoadAsync();
        }

        private async Task LoadAsync()
        {
            try
            {
                var result = await CountriesService.GetPageAsync(size: 100);
                CountriesGrid.ItemsSource = result.Items;
            }
            catch (ApiException ex)
            {
                MessageBox.Show(ex.Message, "Ошибка", MessageBoxButton.OK, MessageBoxImage.Warning);
            }
            catch (Exception ex)
            {
                MessageBox.Show($"Не удалось загрузить страны: {ex.Message}");
            }
        }

        private void AddButton_Click(object sender, RoutedEventArgs e)
        {
            NavigationService?.Navigate(new CountryEditPage());
        }

        private void EditButton_Click(object sender, RoutedEventArgs e)
        {
            if (CountriesGrid.SelectedItem is not CountryDto selected)
            {
                MessageBox.Show("Выберите страну в таблице.");
                return;
            }

            NavigationService?.Navigate(new CountryEditPage(selected));
        }

        private async void DeleteButton_Click(object sender, RoutedEventArgs e)
        {
            if (CountriesGrid.SelectedItem is not CountryDto selected)
            {
                MessageBox.Show("Выберите страну в таблице.");
                return;
            }

            var answer = MessageBox.Show($"Удалить страну «{selected.Name}»?",
                "Подтверждение", MessageBoxButton.YesNo, MessageBoxImage.Question);
            if (answer != MessageBoxResult.Yes) return;

            try
            {
                await CountriesService.DeleteAsync(selected.Id);
                await LoadAsync();
            }
            catch (ApiException ex)
            {
                MessageBox.Show(ex.Message, "Ошибка", MessageBoxButton.OK, MessageBoxImage.Warning);
            }
        }
    }
}
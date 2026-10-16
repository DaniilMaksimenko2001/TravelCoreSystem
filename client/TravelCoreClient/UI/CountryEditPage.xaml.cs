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
using System.Linq;
using TravelCoreClient.Models;
using TravelCoreClient.Services;

namespace TravelCoreClient
{
    public partial class CountryEditPage : Page
    {
        private readonly CountryDto? _country;   // null = создание

        public CountryEditPage(CountryDto? country = null)
        {
            InitializeComponent();
            _country = country;

            if (_country != null)
            {
                HeaderText.Text = "Изменение страны";
                NameBox.Text = _country.Name;
                CodeBox.Text = _country.Code;
            }
        }

        private async void Save_Click(object sender, RoutedEventArgs e)
        {
            ErrorText.Text = "";

            var name = NameBox.Text.Trim();
            var code = CodeBox.Text.Trim().ToUpperInvariant();

            if (name.Length == 0)
            {
                ErrorText.Text = "Введите название страны.";
                return;
            }

            if (code.Length is < 2 or > 3 || !code.All(char.IsLetter))
            {
                ErrorText.Text = "Код должен состоять из 2–3 букв.";
                return;
            }

            var request = new CountryRequest { Name = name, Code = code };

            SaveButton.IsEnabled = false;
            try
            {
                if (_country == null)
                    await CountriesService.CreateAsync(request);
                else
                    await CountriesService.UpdateAsync(_country.Id, request);

                GoBack();
            }
            catch (ApiException ex)
            {
                ErrorText.Text = ex.Message;
            }
            catch (Exception ex)
            {
                ErrorText.Text = $"Не удалось сохранить: {ex.Message}";
            }
            finally
            {
                SaveButton.IsEnabled = true;
            }
        }

        private void Cancel_Click(object sender, RoutedEventArgs e) => GoBack();

        private void GoBack()
        {
            if (NavigationService?.CanGoBack == true)
                NavigationService.GoBack();
            else
                NavigationService?.Navigate(new CountriesPage());
        }
    }
}
